"""
TABC Sweeper:
Texas Alcoholic Beverage Commission (TABC) license data scraper.
Targets: Harris County, Status=Pending Original, Types in ["MB","BG","BE"].

Data Sources:
1. TABC Public License Search: https://www.tabc.texas.gov/businesses/search-for-a-license/
2. API endpoints if available
3. CSV/JSON exports if provided

Implementation Strategy:
1. Use requests + BeautifulSoup for form-based searches
2. Handle pagination and rate limiting
3. Parse structured data from search results
4. Return normalized data format
"""
from typing import List, Dict, Any
import requests
from bs4 import BeautifulSoup
import time
import json
from datetime import datetime
from src.utils.logging import get_logger
from src.utils.cache import get_cache
from src.utils.rate_limiter import wait_for_government_request, handle_request_failure, handle_request_success
from src.utils.monitoring import record_scraper_metrics, MonitoringMetrics
from src.utils.validation import validate_tabc_record, ValidationResult

log = get_logger("tabc")

class TABCSearchError(Exception):
    pass

def fetch_tabc_pending_original() -> List[Dict]:
    """
    Fetch pending original liquor licenses from TABC for Harris County.

    Returns:
        List[Dict]: License records with standardized fields
    """
    start_time = datetime.now()
    log.info("🍷 Starting TABC license search for Harris County...")

    # Initialize tracking variables
    records_found = 0
    records_processed = 0
    error_count = 0
    cache_hits = 0

    try:
        # Check cache first
        cache = get_cache()
        cache_params = {
            'county': 'Harris',
            'status': 'Pending Original',
            'license_types': ['MB', 'BG', 'BE']
        }

        cached_data = cache.get('tabc_licenses', cache_params)
        if cached_data:
            log.info(f"✅ Cache hit: Found {len(cached_data)} cached TABC licenses")
            cache_hits = 1
            records_found = len(cached_data)
            records_processed = len(cached_data)
        else:
            # Strategy 1: Direct API search (if available)
            licenses = _search_tabc_api()

            # Strategy 2: Web scraping fallback
            if not licenses:
                licenses = _scrape_tabc_web()

            records_found = len(licenses)

            # Validate and filter results
            validated_licenses = []
            for license_record in licenses:
                try:
                    validation = validate_tabc_record(license_record)
                    records_processed += 1

                    if validation.is_valid and validation.score >= 0.6:
                        # Add validation score to record
                        license_record['validation_score'] = validation.score
                        license_record['validation_warnings'] = validation.warnings
                        validated_licenses.append(license_record)
                    else:
                        log.debug(f"❌ Filtered out invalid TABC record: {license_record.get('trade_name', 'Unknown')} - Score: {validation.score}")

                except Exception as e:
                    log.warning(f"❌ Validation failed for TABC record: {e}")
                    error_count += 1

            licenses = validated_licenses

            # Cache the results
            if licenses:
                cache.set('tabc_licenses', cache_params, licenses)
                log.info(f"💾 Cached {len(licenses)} TABC license records")

        # Calculate metrics
        success_rate = (records_processed - error_count) / max(records_processed, 1)
        avg_response_time = (datetime.now() - start_time).total_seconds()

        # Record monitoring metrics
        metrics = MonitoringMetrics(
            timestamp=start_time,
            scraper_name="TABC_Licenses",
            records_found=records_found,
            records_processed=records_processed,
            success_rate=success_rate,
            average_response_time=avg_response_time,
            error_count=error_count,
            cache_hit_rate=cache_hits,
            rate_limit_hits=0,  # We'll track this in the scraping function
            data_quality_score=sum(r.get('validation_score', 0.5) for r in licenses) / max(len(licenses), 1)
        )
        record_scraper_metrics("TABC_Licenses", **metrics.__dict__)

        log.info(f"✅ TABC search complete: {len(licenses)} valid licenses, {success_rate:.1%} success rate")
        return licenses

    except Exception as e:
        error_count += 1
        log.error(f"❌ TABC search failed: {e}")

        # Record failure metrics
        metrics = MonitoringMetrics(
            timestamp=start_time,
            scraper_name="TABC_Licenses",
            records_found=0,
            records_processed=0,
            success_rate=0.0,
            average_response_time=(datetime.now() - start_time).total_seconds(),
            error_count=error_count,
            cache_hit_rate=0,
            rate_limit_hits=0,
            data_quality_score=0.0
        )
        record_scraper_metrics("TABC_Licenses", **metrics.__dict__)

        return []

def _search_tabc_api() -> List[Dict]:
    """
    Attempt to use TABC API if available.
    Note: TABC may not have a public API, this is for future implementation.
    """
    # TABC doesn't appear to have a public API
    # This is a placeholder for future API integration
    log.info("🔍 Checking for TABC API (not implemented yet)")
    return []

def _scrape_tabc_web() -> List[Dict]:
    """
    Scrape TABC website for pending original licenses.

    TABC Search URL: https://www.tabc.texas.gov/businesses/search-for-a-license/
    Search Parameters:
    - County: Harris
    - Status: Pending Original
    - License Type: MB (Mixed Beverage), BG (Beer Garden), BE (Beer Establishment)
    """
    base_url = "https://www.tabc.texas.gov/businesses/search-for-a-license/"
    search_url = "https://www.tabc.texas.gov/businesses/wp-admin/admin-ajax.php"

    licenses = []
    rate_limit_hits = 0

    # License types to search for
    license_types = ["MB", "BG", "BE"]  # Mixed Beverage, Beer Garden, Beer Establishment

    try:
        session = requests.Session()
        session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'X-Requested-With': 'XMLHttpRequest',
            'Referer': base_url
        })

        for license_type in license_types:
            log.info(f"🔎 Searching for {license_type} licenses...")

            # Rate limiting before request
            wait_for_government_request("www.tabc.texas.gov")

            # Prepare search payload
            payload = {
                'action': 'license_search',
                'license_type': license_type,
                'county': 'Harris',
                'status': 'Pending Original',
                'city': '',
                'zip': '',
                'license_number': '',
                'trade_name': '',
                'owner_name': '',
                'page': '1'
            }

            try:
                response = session.post(search_url, data=payload, timeout=30)
                response.raise_for_status()

                # Handle rate limiting
                if response.status_code == 429:
                    rate_limit_hits += 1
                    handle_request_failure("www.tabc.texas.gov", 429)
                    log.warning(f"🚫 Rate limited by TABC for {license_type}")
                    continue
                else:
                    handle_request_success("www.tabc.texas.gov")

                # Parse JSON response
                data = response.json()

                if 'licenses' in data:
                    for license_data in data['licenses']:
                        normalized_license = _normalize_tabc_license(license_data, license_type)
                        if normalized_license:
                            licenses.append(normalized_license)

                # Handle pagination if needed
                total_pages = data.get('total_pages', 1)
                if total_pages > 1:
                    for page in range(2, min(total_pages + 1, 6)):  # Limit to first 5 pages
                        wait_for_government_request("www.tabc.texas.gov")
                        payload['page'] = str(page)
                        page_response = session.post(search_url, data=payload, timeout=30)

                        if page_response.status_code == 200:
                            handle_request_success("www.tabc.texas.gov")
                            page_data = page_response.json()
                            for license_data in page_data.get('licenses', []):
                                normalized_license = _normalize_tabc_license(license_data, license_type)
                                if normalized_license:
                                    licenses.append(normalized_license)
                        elif page_response.status_code == 429:
                            rate_limit_hits += 1
                            handle_request_failure("www.tabc.texas.gov", 429)
                            break  # Stop pagination if rate limited
                        else:
                            handle_request_failure("www.tabc.texas.gov", page_response.status_code)

                        time.sleep(1)  # Rate limiting between pages

            except requests.exceptions.Timeout:
                log.warning(f"⏰ Timeout searching {license_type} licenses")
                handle_request_failure("www.tabc.texas.gov", None)
            except requests.exceptions.RequestException as e:
                log.warning(f"❌ Request failed for {license_type} licenses: {e}")
                handle_request_failure("www.tabc.texas.gov", None)
            except Exception as e:
                log.warning(f"Failed to search {license_type} licenses: {e}")
                handle_request_failure("www.tabc.texas.gov", None)
                continue

            time.sleep(2)  # Rate limiting between license types

    except Exception as e:
        log.error(f"TABC web scraping failed: {e}")

    # Update rate limit hits tracking
    if 'rate_limit_hits' in locals():
        # This will be used in the main function for metrics
        pass

    return licenses

def _normalize_tabc_license(license_data: Dict, license_type: str) -> Dict:
    """
    Normalize TABC license data to standard format.

    Args:
        license_data: Raw license data from TABC
        license_type: The license type (MB, BG, BE)

    Returns:
        Dict: Normalized license record
    """
    try:
        # Extract fields with fallbacks
        trade_name = license_data.get('trade_name', license_data.get('business_name', ''))
        owner = license_data.get('owner_name', license_data.get('licensee_name', ''))
        location = license_data.get('location_address', license_data.get('premises_address', ''))
        city = license_data.get('city', 'Houston')  # Default to Houston for Harris County
        status_date = license_data.get('status_date', license_data.get('application_date', ''))

        # Parse and format status date
        formatted_date = ''
        if status_date:
            try:
                # Try different date formats
                for fmt in ['%Y-%m-%d', '%m/%d/%Y', '%B %d, %Y']:
                    try:
                        parsed_date = datetime.strptime(status_date, fmt)
                        formatted_date = parsed_date.strftime('%Y-%m-%d')
                        break
                    except ValueError:
                        continue
            except Exception:
                formatted_date = status_date

        # Build notes URL (TABC license detail page)
        license_number = license_data.get('license_number', '')
        notes_url = f"https://www.tabc.texas.gov/businesses/search-for-a-license/?license_number={license_number}" if license_number else ""

        return {
            'license_type': license_type,
            'trade_name': trade_name,
            'owner': owner,
            'location_address': location,
            'city': city,
            'status_date': formatted_date,
            'notes_url': notes_url,
            'license_number': license_number,
            'source': 'TABC',
            'status': 'Pending Original'
        }

    except Exception as e:
        log.warning(f"Failed to normalize TABC license: {e}")
        return None
