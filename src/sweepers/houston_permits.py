"""
City of Houston Building Permits Sweeper:
Scrape Houston building permit data for commercial restaurant/bar projects.

Data Sources:
1. City of Houston Permits Portal: https://houstonpermitting.com/
2. Permit search API or web interface
3. CSV/JSON exports if available

Search Criteria:
- Commercial restaurant/bar/tenant finish-out permits
- Keywords: restaurant, bar, kitchen, tenant finish-out, food, hospitality
- Recent permits (sold within last 90 days)
- Focus on food service establishments

Fields to extract:
- project_no: Permit/project number
- job_addr: Job address
- desc: Project description
- buyer_or_applicant: Business/owner name
- sold_date: Permit sold date
- est_cost: Estimated project cost
- detail_url: Link to detailed permit information
"""
from typing import List, Dict, Any
import requests
from bs4 import BeautifulSoup
import time
import json
import re
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlparse
from src.utils.logging import get_logger
from src.utils.cache import get_cache
from src.utils.rate_limiter import wait_for_government_request, handle_request_failure, handle_request_success
from src.utils.monitoring import record_scraper_metrics, MonitoringMetrics
from src.utils.validation import validate_permit_record, ValidationResult

log = get_logger("houston_permits")

class HoustonPermitsError(Exception):
    pass

def fetch_sold_permits_restaurant_like() -> List[Dict]:
    """
    Fetch recently sold restaurant/bar permits from City of Houston.

    Returns:
        List[Dict]: Permit records with standardized fields
    """
    start_time = datetime.now()
    log.info("🏗️ Starting Houston permits search for restaurant projects...")

    # Initialize tracking variables
    records_found = 0
    records_processed = 0
    error_count = 0
    cache_hits = 0

    try:
        # Check cache first
        cache = get_cache()
        cache_params = {
            'permit_type': 'commercial',
            'keywords': ['restaurant', 'bar', 'kitchen', 'tenant finish-out', 'food', 'hospitality'],
            'date_range': '90'  # Last 90 days
        }

        cached_data = cache.get('houston_permits', cache_params)
        if cached_data:
            log.info(f"✅ Cache hit: Found {len(cached_data)} cached Houston permits")
            cache_hits = 1
            records_found = len(cached_data)
            records_processed = len(cached_data)
        else:
            # Strategy 1: Direct API search (if available)
            permits = _search_houston_api()

            # Strategy 2: Web scraping fallback
            if not permits:
                permits = _scrape_houston_web()

            records_found = len(permits)

            # Validate and filter results
            validated_permits = []
            for permit_record in permits:
                try:
                    validation = validate_permit_record(permit_record)
                    records_processed += 1

                    if validation.is_valid and validation.score >= 0.6:
                        # Add validation score to record
                        permit_record['validation_score'] = validation.score
                        permit_record['validation_warnings'] = validation.warnings
                        validated_permits.append(permit_record)
                    else:
                        log.debug(f"❌ Filtered out invalid permit record: {permit_record.get('buyer_or_applicant', 'Unknown')} - Score: {validation.score}")

                except Exception as e:
                    log.warning(f"❌ Validation failed for permit record: {e}")
                    error_count += 1

            permits = validated_permits

            # Cache the results
            if permits:
                cache.set('houston_permits', cache_params, permits)
                log.info(f"💾 Cached {len(permits)} Houston permit records")

        # Calculate metrics
        success_rate = (records_processed - error_count) / max(records_processed, 1)
        avg_response_time = (datetime.now() - start_time).total_seconds()

        # Record monitoring metrics
        metrics = MonitoringMetrics(
            timestamp=start_time,
            scraper_name="Houston_Permits",
            records_found=records_found,
            records_processed=records_processed,
            success_rate=success_rate,
            average_response_time=avg_response_time,
            error_count=error_count,
            cache_hit_rate=cache_hits,
            rate_limit_hits=0,  # We'll track this in the scraping function
            data_quality_score=sum(r.get('validation_score', 0.5) for r in permits) / max(len(permits), 1)
        )
        record_scraper_metrics("Houston_Permits", **metrics.__dict__)

        log.info(f"✅ Houston permits search complete: {len(permits)} valid permits, {success_rate:.1%} success rate")
        return permits

    except Exception as e:
        error_count += 1
        log.error(f"❌ Houston permits search failed: {e}")

        # Record failure metrics
        metrics = MonitoringMetrics(
            timestamp=start_time,
            scraper_name="Houston_Permits",
            records_found=0,
            records_processed=0,
            success_rate=0.0,
            average_response_time=(datetime.now() - start_time).total_seconds(),
            error_count=error_count,
            cache_hit_rate=0,
            rate_limit_hits=0,
            data_quality_score=0.0
        )
        record_scraper_metrics("Houston_Permits", **metrics.__dict__)

        return []

def _search_houston_api() -> List[Dict]:
    """
    Attempt to use Houston permits API if available.
    Note: Check for any public API endpoints.
    """
    # City of Houston may have API endpoints for permits data
    # This is a placeholder for future API integration
    log.info("🔍 Checking for Houston permits API (not implemented yet)")

    # Potential API endpoints to check:
    # https://houstonpermitting.com/api/permits
    # https://data.houstontx.gov/api endpoints
    # https://www.houstontx.gov/departments/development-services/permits/

    return []

def _scrape_houston_web() -> List[Dict]:
    """
    Scrape Houston permitting website for restaurant-related permits.

    Search Strategy:
    1. Use permit search form with restaurant keywords
    2. Parse search results for relevant permits
    3. Extract detailed information from permit detail pages
    4. Filter for recent permits (last 90 days)
    """
    base_url = "https://houstonpermitting.com/"
    search_url = "https://houstonpermitting.com/permits/search"

    permits = []
    rate_limit_hits = 0

    # Restaurant-related keywords for permit search
    search_keywords = [
        "restaurant",
        "bar",
        "kitchen",
        "food service",
        "tenant finish",
        "tenant finish-out",
        "hospitality",
        "dining",
        "cafe",
        "bistro",
        "grill",
        "tavern"
    ]

    try:
        session = requests.Session()
        session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1'
        })

        for keyword in search_keywords:
            log.info(f"🔎 Searching Houston permits for: '{keyword}'")

            # Rate limiting before request
            wait_for_government_request("houstonpermitting.com")

            # Prepare search payload
            payload = {
                'search_type': 'permits',
                'keyword': keyword,
                'permit_type': 'commercial',
                'date_range': '90',  # Last 90 days
                'page': '1'
            }

            try:
                # Submit search form
                response = session.post(search_url, data=payload, timeout=30)
                response.raise_for_status()

                # Handle rate limiting
                if response.status_code == 429:
                    rate_limit_hits += 1
                    handle_request_failure("houstonpermitting.com", 429)
                    log.warning(f"🚫 Rate limited by Houston permits for '{keyword}'")
                    continue
                else:
                    handle_request_success("houstonpermitting.com")

                # Parse search results
                soup = BeautifulSoup(response.content, 'html.parser')

                # Find permit table/list
                permit_rows = _extract_permit_rows(soup)
                log.info(f"📋 Found {len(permit_rows)} potential permits for '{keyword}'")

                for permit_data in permit_rows:
                    normalized_permit = _normalize_houston_permit(permit_data)
                    if normalized_permit and _is_restaurant_related(normalized_permit):
                        permits.append(normalized_permit)

                # Handle pagination
                pagination_links = soup.select('a[href*="page="]')
                for link in pagination_links[:3]:  # Limit to first 3 pages
                    page_url = urljoin(base_url, link.get('href'))
                    if page_url != search_url:
                        wait_for_government_request("houstonpermitting.com")
                        page_response = session.get(page_url, timeout=30)

                        if page_response.status_code == 200:
                            handle_request_success("houstonpermitting.com")
                            page_soup = BeautifulSoup(page_response.content, 'html.parser')
                            page_permit_rows = _extract_permit_rows(page_soup)

                            for permit_data in page_permit_rows:
                                normalized_permit = _normalize_houston_permit(permit_data)
                                if normalized_permit and _is_restaurant_related(normalized_permit):
                                    permits.append(normalized_permit)
                        elif page_response.status_code == 429:
                            rate_limit_hits += 1
                            handle_request_failure("houstonpermitting.com", 429)
                            break  # Stop pagination if rate limited
                        else:
                            handle_request_failure("houstonpermitting.com", page_response.status_code)

                        time.sleep(1)  # Rate limiting between pages

            except requests.exceptions.Timeout:
                log.warning(f"⏰ Timeout searching permits for '{keyword}'")
                handle_request_failure("houstonpermitting.com", None)
            except requests.exceptions.RequestException as e:
                log.warning(f"❌ Request failed for '{keyword}' permits: {e}")
                handle_request_failure("houstonpermitting.com", None)
            except Exception as e:
                log.warning(f"Failed to search permits for '{keyword}': {e}")
                handle_request_failure("houstonpermitting.com", None)
                continue

            time.sleep(2)  # Rate limiting between searches

    except Exception as e:
        log.error(f"Houston permits web scraping failed: {e}")

    # Remove duplicates based on project number
    unique_permits = []
    seen_project_nos = set()

    for permit in permits:
        project_no = permit.get('project_no', '')
        if project_no and project_no not in seen_project_nos:
            unique_permits.append(permit)
            seen_project_nos.add(project_no)

    log.info(f"🧹 Removed {len(permits) - len(unique_permits)} duplicate permits")

    return unique_permits

def _extract_permit_rows(soup: BeautifulSoup) -> List[Dict]:
    """
    Extract permit data from search results page.

    Args:
        soup: BeautifulSoup object of search results page

    Returns:
        List[Dict]: Raw permit data from page
    """
    permits = []

    # Look for permit table rows
    table_rows = soup.select('table tr, .permit-row, .permit-item')

    for row in table_rows:
        permit_data = {}

        # Extract data from table cells or divs
        cells = row.select('td, .permit-field')

        if len(cells) >= 6:  # Minimum expected fields
            permit_data = {
                'project_no': cells[0].get_text(strip=True) if len(cells) > 0 else '',
                'job_addr': cells[1].get_text(strip=True) if len(cells) > 1 else '',
                'desc': cells[2].get_text(strip=True) if len(cells) > 2 else '',
                'buyer_or_applicant': cells[3].get_text(strip=True) if len(cells) > 3 else '',
                'sold_date': cells[4].get_text(strip=True) if len(cells) > 4 else '',
                'est_cost': cells[5].get_text(strip=True) if len(cells) > 5 else '',
            }

            # Find detail URL
            detail_link = row.select_one('a[href*="permit"]')
            if detail_link:
                permit_data['detail_url'] = urljoin("https://houstonpermitting.com/", detail_link.get('href'))

            permits.append(permit_data)

    return permits

def _normalize_houston_permit(permit_data: Dict) -> Dict:
    """
    Normalize Houston permit data to standard format.

    Args:
        permit_data: Raw permit data from scraping

    Returns:
        Dict: Normalized permit record
    """
    try:
        # Clean and normalize fields
        project_no = permit_data.get('project_no', '').strip()
        job_addr = permit_data.get('job_addr', '').strip()
        desc = permit_data.get('desc', '').strip()
        buyer_or_applicant = permit_data.get('buyer_or_applicant', '').strip()
        sold_date = permit_data.get('sold_date', '').strip()
        est_cost = permit_data.get('est_cost', '').strip()
        detail_url = permit_data.get('detail_url', '')

        # Parse and format sold date
        formatted_date = ''
        if sold_date:
            try:
                # Try different date formats
                for fmt in ['%Y-%m-%d', '%m/%d/%Y', '%B %d, %Y', '%d-%b-%Y']:
                    try:
                        parsed_date = datetime.strptime(sold_date, fmt)
                        formatted_date = parsed_date.strftime('%Y-%m-%d')
                        break
                    except ValueError:
                        continue
            except Exception:
                formatted_date = sold_date

        # Clean estimated cost (remove $ and commas)
        clean_cost = ''
        if est_cost:
            cost_match = re.search(r'[\d,]+(?:\.\d{2})?', est_cost.replace('$', '').replace(',', ''))
            if cost_match:
                clean_cost = cost_match.group()

        return {
            'project_no': project_no,
            'job_addr': job_addr,
            'desc': desc,
            'buyer_or_applicant': buyer_or_applicant,
            'sold_date': formatted_date,
            'est_cost': clean_cost,
            'detail_url': detail_url,
            'source': 'City of Houston Permits',
            'search_keywords': 'restaurant,bar,kitchen,tenant finish-out,food,hospitality'
        }

    except Exception as e:
        log.warning(f"Failed to normalize Houston permit: {e}")
        return None

def _is_restaurant_related(permit: Dict) -> bool:
    """
    Determine if a permit is restaurant-related based on description and other fields.

    Args:
        permit: Normalized permit data

    Returns:
        bool: True if permit appears to be restaurant-related
    """
    text_to_check = ' '.join([
        permit.get('desc', ''),
        permit.get('buyer_or_applicant', ''),
        permit.get('job_addr', '')
    ]).lower()

    restaurant_keywords = [
        'restaurant', 'bar', 'tavern', 'grill', 'cafe', 'diner', 'bistro',
        'kitchen', 'food service', 'hospitality', 'dining', 'catering',
        'brewery', 'distillery', 'winery', 'pub', 'lounge', 'nightclub',
        'tenant finish', 'tenant finish-out', 'food prep', 'commercial kitchen'
    ]

    return any(keyword in text_to_check for keyword in restaurant_keywords)
