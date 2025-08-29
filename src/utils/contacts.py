import re
import requests
from urllib.parse import urlparse, urljoin
from typing import List, Optional, Tuple
from bs4 import BeautifulSoup


def extract_emails(text: str) -> List[str]:
    """Extract email addresses from text with improved regex."""
    if not text:
        return []

    # More comprehensive email regex
    email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
    emails = re.findall(email_pattern, text, re.IGNORECASE)

    # Filter out common non-contact emails
    exclude_patterns = [
        r'privacy@', r'noreply@', r'donotreply@', r'no-reply@',
        r'contact-form@', r'wordpress@', r'mail@', r'info@.*\.(com|org)$'
    ]

    filtered_emails = []
    for email in emails:
        email_lower = email.lower()
        if not any(re.search(pattern, email_lower) for pattern in exclude_patterns):
            filtered_emails.append(email)

    return sorted(set(filtered_emails))


def extract_phones(text: str) -> List[str]:
    """Extract phone numbers from text with improved patterns."""
    if not text:
        return []

    # Multiple phone number patterns for better coverage
    patterns = [
        r'\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}',  # (123) 456-7890 or 123-456-7890
        r'\d{3}[-.\s]\d{3}[-.\s]\d{4}',         # 123-456-7890
        r'\(\d{3}\)\s*\d{3}[-.\s]\d{4}',       # (123) 456-7890
        r'\d{10}',                             # 1234567890
        r'\+?1?\s*\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}',  # +1 (123) 456-7890
    ]

    phones = []
    for pattern in patterns:
        phones.extend(re.findall(pattern, text))

    return sorted(set(phones))


def extract_websites(text: str) -> List[str]:
    """Extract website URLs from text."""
    if not text:
        return []

    # URL pattern to find websites
    url_pattern = r'https?://(?:[-\w.])+(?:\:[0-9]+)?(?:/(?:[\w/_.])*(?:\?(?:[\w&=%.])*)?(?:\#(?:[\w.])*)?)?'
    urls = re.findall(url_pattern, text, re.IGNORECASE)

    # Also look for domain-only mentions
    domain_pattern = r'\b(?:www\.)?[a-zA-Z0-9-]+\.[a-zA-Z]{2,}(?:\.[a-zA-Z]{2,})?\b'
    domains = re.findall(domain_pattern, text)

    # Convert domains to full URLs if they don't start with http
    full_urls = []
    for url in urls:
        if url.startswith(('http://', 'https://')):
            full_urls.append(url)
        else:
            full_urls.append(f'https://{url}')

    # Convert domains to URLs
    for domain in domains:
        if not domain.startswith('www.'):
            domain = f'www.{domain}'
        full_urls.append(f'https://{domain}')

    return sorted(set(full_urls))


def extract_restaurant_domain(text: str, restaurant_name: str) -> Optional[str]:
    """
    Extract the most likely official restaurant domain from article text.

    Args:
        text: Article content
        restaurant_name: Name of the restaurant

    Returns:
        Official restaurant domain URL or None
    """
    if not text or not restaurant_name:
        return None

    websites = extract_websites(text)
    if not websites:
        return None

    # Normalize restaurant name for comparison
    name_normalized = re.sub(r'[^\w\s]', '', restaurant_name.lower())

    # Look for domains that likely belong to the restaurant
    restaurant_domains = []

    for website in websites:
        try:
            parsed = urlparse(website)
            domain = parsed.netloc.lower()

            # Remove www. prefix for comparison
            if domain.startswith('www.'):
                domain = domain[4:]

            # Check if restaurant name appears in domain
            domain_parts = domain.split('.')
            domain_name = domain_parts[0] if domain_parts else ""

            # Simple heuristic: if restaurant name words appear in domain
            name_words = set(re.findall(r'\w+', name_normalized))
            domain_words = set(re.findall(r'\w+', domain_name))

            # Calculate overlap
            overlap = len(name_words.intersection(domain_words))
            if overlap > 0:
                restaurant_domains.append((website, overlap))

        except Exception:
            continue

    if restaurant_domains:
        # Return the domain with highest name overlap
        restaurant_domains.sort(key=lambda x: x[1], reverse=True)
        return restaurant_domains[0][0]

    # Fallback: return first non-social media domain
    social_domains = ['facebook.com', 'twitter.com', 'instagram.com', 'linkedin.com', 'youtube.com']
    for website in websites:
        try:
            parsed = urlparse(website)
            domain = parsed.netloc.lower()
            if not any(social in domain for social in social_domains):
                return website
        except Exception:
            continue

    return None


def scrape_official_site(url: str, timeout: int = 10) -> Tuple[List[str], List[str]]:
    """
    Scrape official restaurant website for contact information.

    Args:
        url: Restaurant website URL
        timeout: Request timeout in seconds

    Returns:
        Tuple of (emails, phones) found on the site
    """
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }

        response = requests.get(url, headers=headers, timeout=timeout)
        response.raise_for_status()

        soup = BeautifulSoup(response.content, 'html.parser')

        # Remove script and style elements
        for script in soup(["script", "style"]):
            script.decompose()

        # Get text content
        text = soup.get_text(separator=' ', strip=True)

        # Extract contact info
        emails = extract_emails(text)
        phones = extract_phones(text)

        return emails, phones

    except Exception as e:
        print(f"Failed to scrape {url}: {e}")
        return [], []
