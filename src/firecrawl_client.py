"""
ScrapingDog Web Scraper - Professional Alternative to Open Source Scraping
Uses ScrapingDog API to bypass rate limits and anti-bot measures
"""

import requests
from bs4 import BeautifulSoup
from typing import List, Dict, Any
import time
import re
from datetime import datetime
from src.config import settings
from src.utils.logging import get_logger
from src.utils.dates import to_iso
import os

log = get_logger("scraper")

class SearchResult:
    def __init__(self, title: str, url: str, description: str = "", snippet: str = ""):
        self.title = title
        self.url = url
        self.description = description
        self.snippet = snippet
        self.markdown = description or snippet

class SearchResults:
    def __init__(self, results: List[SearchResult]):
        self.web = results

class ScrapingDogScraper:
    """Professional open source web scraper using proven libraries"""

    def __init__(self):
        self.api_key = os.getenv("SCRAPINGDOG_API_KEY")
        self.scrape_url = "https://api.scrapingdog.com/scrape"
        self.google_url = "https://api.scrapingdog.com/google"

        if not self.api_key:
            raise ValueError("SCRAPINGDOG_API_KEY environment variable is required")

        log.info("✅ ScrapingDog scraper initialized with API key")

    def search(self, query: str, limit: int = 25, tbs: str = "qdr:w") -> SearchResults:
        """Search using Google via ScrapingDog Google Search API"""
        log.info(f"🔍 Searching Google via ScrapingDog for: {query[:50]}...")

        try:
            # ScrapingDog Google Search API parameters
            params = {
                'api_key': self.api_key,
                'query': query,
                'results': min(limit, 20),
                'country': 'us'
            }

            response = requests.get(self.google_url, params=params, timeout=30)
            response.raise_for_status()

            # Parse JSON response
            data = response.json()
            results = []

            # Check if we got organic results
            if 'organic_results' in data:
                for result in data['organic_results'][:limit]:
                    try:
                        title = result.get('title', '')
                        url = result.get('link', '')
                        snippet = result.get('snippet', '')

                        if title and url:
                            results.append(SearchResult(
                                title=title,
                                url=url,
                                description=snippet,
                                snippet=snippet
                            ))

                    except Exception as e:
                        log.debug(f"Failed to parse search result: {e}")
                        continue

            log.info(f"✅ Found {len(results)} search results via ScrapingDog")
            return SearchResults(results)

        except Exception as e:
            log.error(f"ScrapingDog search failed for query '{query}': {e}")
            return SearchResults([])

    def scrape(self, url: str) -> Dict[str, Any]:
        """Scrape a single URL using ScrapingDog API (with fallback)"""
        log.info(f"📄 Scraping via ScrapingDog: {url}")

        try:
            # ScrapingDog API parameters
            params = {
                'api_key': self.api_key,
                'url': url,
                'premium': 'true',
                'country': 'US',
                'render': 'false'
            }

            response = requests.get(self.scrape_url, params=params, timeout=30)
            response.raise_for_status()

            # Parse with BeautifulSoup
            soup = BeautifulSoup(response.text, 'html.parser')

            # Extract text content
            text = soup.get_text(separator='\n', strip=True)

            # Extract title
            title_elem = soup.find('title')
            title = title_elem.get_text().strip() if title_elem else ""

            # Extract contact information
            emails = self._extract_emails(text)
            phones = self._extract_phones(text)

            # Extract restaurant information
            restaurant_info = self._extract_restaurant_info(text, title)

            result = {
                "markdown": text,
                "title": title,
                "emails": emails,
                "phones": phones,
                "url": url,
                **restaurant_info
            }

            log.info(f"✅ Extracted {len(emails)} emails, {len(phones)} phones, restaurant: {restaurant_info.get('restaurant_name', 'N/A')}")
            return result

        except Exception as e:
            log.warning(f"ScrapingDog scrape failed for {url}: {e}")

            # Fallback: return basic info from URL and search result metadata
            # This allows the pipeline to continue with AI validation even if scraping fails
            return {
                "markdown": f"Content from {url} - scraping temporarily unavailable",
                "title": url.split('/')[-1] if '/' in url else "Scraped Content",
                "emails": [],
                "phones": [],
                "url": url,
                "restaurant_name": None,
                "opening_date": None,
                "city": "Houston",  # Default to Houston area
                "scraping_failed": True
            }

    def extract(self, urls: List[str]) -> Dict[str, Any]:
        """Extract structured data from multiple URLs"""
        log.info(f"🔍 Extracting data from {len(urls)} URLs via ScrapingDog")
        results = []

        for i, url in enumerate(urls):
            try:
                log.info(f"  📄 Processing URL {i+1}/{len(urls)}: {url[:50]}...")
                scraped_data = self.scrape(url)
                results.append(scraped_data)

                # Rate limiting - ScrapingDog is more tolerant but still be respectful
                if i < len(urls) - 1:
                    time.sleep(1.0)

            except Exception as e:
                log.warning(f"Failed to extract from {url}: {e}")
                results.append({
                    "restaurant_name": None,
                    "opening_date": None,
                    "city": None,
                    "url": url,
                    "title": "",
                    "emails": [],
                    "phones": [],
                })

        log.info(f"🎯 ScrapingDog extraction complete! Processed {len(results)} URLs")
        return {"data": results}



    def _extract_emails(self, text: str) -> List[str]:
        """Extract email addresses from text"""
        # More comprehensive email regex
        email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        emails = re.findall(email_pattern, text, re.IGNORECASE)
        return list(set(emails))

    def _extract_phones(self, text: str) -> List[str]:
        """Extract phone numbers from text"""
        phone_patterns = [
            r'\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}',
            r'\d{3}[-.\s]\d{3}[-.\s]\d{4}',
            r'\(\d{3}\)\s*\d{3}[-.\s]\d{4}',
        ]

        phones = []
        for pattern in phone_patterns:
            phones.extend(re.findall(pattern, text))

        return list(set(phones))

    def _extract_restaurant_info(self, text: str, title: str) -> Dict[str, Any]:
        """Extract restaurant-specific information using NLP patterns"""
        info = {
            "restaurant_name": None,
            "opening_date": None,
            "city": None
        }

        # Restaurant name patterns (prioritize title)
        name_patterns = [
            r'(?:restaurant|cafe|diner|bistro|grill|kitchen)\s+[""]([^""]+)[""]',
            r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*(?:\s+Restaurant|\s+Cafe|\s+Diner|\s+Bistro|\s+Grill|\s+Kitchen))',
            r'(?:welcome to|introducing|opening)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)',
        ]

        # Check title first
        for pattern in name_patterns:
            match = re.search(pattern, title, re.IGNORECASE)
            if match:
                info["restaurant_name"] = match.group(1).strip()
                break

        # If not found in title, check full text
        if not info["restaurant_name"]:
            for pattern in name_patterns:
                match = re.search(pattern, text, re.IGNORECASE)
                if match:
                    info["restaurant_name"] = match.group(1).strip()
                    break

        # Opening date patterns
        date_patterns = [
            r'(?:opening|opens|grand opening)\s+(?:on\s+)?([A-Za-z]+\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})',
            r'([A-Za-z]+\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})',
            r'(\d{1,2}/\d{1,2}/\d{4})',
            r'(?:coming|opening)\s+(?:this|next)?\s*([A-Za-z]+\s+\d{4})',
        ]

        for pattern in date_patterns:
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                raw_date = match.group(1).strip()
                # Try to normalize the date
                try:
                    normalized_date = to_iso(raw_date)
                    if normalized_date:
                        info["opening_date"] = normalized_date
                        break
                except Exception:
                    # Keep original format if normalization fails
                    info["opening_date"] = raw_date
                    break

        # City patterns (focus on Harris County area)
        city_patterns = [
            r'([A-Z][a-z]+),\s*(?:TX|Texas)',
            r'\b(Houston|Pasadena|Baytown|Bellaire|Galveston|Spring|Katy|The Woodlands|Humble|Deer Park|La Porte|Jacinto City|West University Place|South Houston|Pearland|Friendswood|League City|Texas City|Alvin|Santa Fe|Dickinson|La Marque|TEXAS CITY|ALVIN|SANTA FE|DICKINSON|LA MARQUE)\b',
        ]

        for pattern in city_patterns:
            match = re.search(pattern, text)
            if match:
                city = match.group(1) if ',' in match.group(0) else match.group(0)
                info["city"] = city
                break

        return info

# Create global instance
scraper = ScrapingDogScraper()

# Compatibility functions
def search(query: str, limit: int = 25, tbs: str = "qdr:w"):
    return scraper.search(query, limit, tbs)

def scrape(url: str):
    return scraper.scrape(url)

def extract(urls: List[str]):
    return scraper.extract(urls)
