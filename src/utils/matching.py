"""
Government Data Cross-Referencing Utility

This module provides intelligent matching between restaurant leads and government records:
- TABC liquor license matching
- Houston building permit matching
- Fuzzy name/address matching
- Confidence scoring for matches
"""
from typing import List, Dict, Any, Tuple
import re
import hashlib
from difflib import SequenceMatcher
from src.utils.logging import get_logger

log = get_logger("matching")

def _normalize_name(name: str) -> str:
    """Normalize restaurant name for consistent matching."""
    if not name:
        return ""

    # Remove common business suffixes
    name = re.sub(r'\s+(?:llc|inc|corp|co|restaurant|cafe|diner|bistro|grill|kitchen)\.?\s*$', '', name, flags=re.I)

    # Remove extra whitespace and normalize
    name = re.sub(r'\s+', ' ', name.strip())

    # Remove punctuation that might vary
    name = re.sub(r'[^\w\s]', '', name)

    return name.lower()

def _create_composite_key(name: str, city: str = "", address: str = "") -> str:
    """Create a composite key for deduplication and matching."""
    normalized_name = _normalize_name(name)

    # Create components for composite key
    components = [normalized_name]

    if city:
        # Normalize city name
        normalized_city = city.lower().strip()
        components.append(normalized_city)

    if address:
        # Create address hash for additional uniqueness
        address_hash = hashlib.md5(address.lower().strip().encode()).hexdigest()[:8]
        components.append(address_hash)

    return "|".join(components)

def _calculate_composite_similarity(restaurant: Dict, record: Dict, record_type: str) -> float:
    """
    Calculate similarity using composite key approach to avoid chain collisions.

    Args:
        restaurant: Restaurant lead data
        record: Government record (TABC license or permit)
        record_type: 'tabc' or 'permit'

    Returns:
        float: Confidence score between 0.0 and 1.0
    """
    restaurant_name = restaurant.get('restaurant_name', '')
    restaurant_city = restaurant.get('city', '')

    if record_type == 'tabc':
        record_name = record.get('trade_name', '')
        record_city = record.get('city', '')
        record_address = record.get('address', '')
    else:  # permit
        record_name = record.get('buyer_or_applicant', '')
        record_city = "houston"  # Most permits are for Houston area
        record_address = record.get('address', '')

    # Create composite keys for comparison
    restaurant_key = _create_composite_key(restaurant_name, restaurant_city)
    record_key = _create_composite_key(record_name, record_city, record_address)

    # Exact composite key match gets highest score
    if restaurant_key == record_key:
        return 1.0

    # Calculate component-wise similarities
    name_similarity = SequenceMatcher(None,
                                    _normalize_name(restaurant_name),
                                    _normalize_name(record_name)).ratio()

    city_similarity = 1.0 if restaurant_city.lower() == record_city.lower() else 0.0

    # Weighted composite score
    composite_score = (name_similarity * 0.7) + (city_similarity * 0.3)

    return round(composite_score, 3)

def match_restaurants_with_government_data(
    restaurants: List[Dict],
    tabc_licenses: List[Dict],
    houston_permits: List[Dict]
) -> List[Dict]:
    """
    Cross-reference restaurant leads with government data.

    Args:
        restaurants: List of restaurant lead dictionaries
        tabc_licenses: List of TABC license records
        houston_permits: List of Houston permit records

    Returns:
        List[Dict]: Restaurants enriched with government data matches
    """
    log.info(f"🔗 Cross-referencing {len(restaurants)} restaurants with government data...")

    enriched_restaurants = []

    for restaurant in restaurants:
        # Match with TABC licenses
        tabc_matches = _find_tabc_matches(restaurant, tabc_licenses)

        # Match with Houston permits
        permit_matches = _find_permit_matches(restaurant, houston_permits)

        # Enrich restaurant with matches
        enriched_restaurant = restaurant.copy()
        enriched_restaurant.update({
            'tabc_matches': tabc_matches,
            'permit_matches': permit_matches,
            'government_data_score': _calculate_government_score(tabc_matches, permit_matches),
            'matched_licenses': [match['license'] for match in tabc_matches],
            'matched_permits': [match['permit'] for match in permit_matches]
        })

        enriched_restaurants.append(enriched_restaurant)

    total_matches = sum(len(r.get('tabc_matches', [])) + len(r.get('permit_matches', []))
                       for r in enriched_restaurants)
    log.info(f"✅ Found {total_matches} government data matches across {len(enriched_restaurants)} restaurants")

    return enriched_restaurants

def _find_tabc_matches(restaurant: Dict, tabc_licenses: List[Dict]) -> List[Dict]:
    """
    Find TABC license matches for a restaurant using composite key approach.

    Args:
        restaurant: Restaurant lead data
        tabc_licenses: List of TABC license records

    Returns:
        List[Dict]: Matching license records with confidence scores
    """
    matches = []
    restaurant_name = restaurant.get('restaurant_name', '')

    if not restaurant_name:
        return matches

    for license_record in tabc_licenses:
        # Use composite similarity calculation to avoid chain collisions
        confidence = _calculate_composite_similarity(restaurant, license_record, 'tabc')

        # Threshold for considering a match (slightly lower for composite approach)
        if confidence >= 0.5:
            matches.append({
                'license': license_record,
                'confidence': confidence,
                'match_type': 'composite_similarity',
                'composite_key': _create_composite_key(
                    restaurant_name,
                    restaurant.get('city', ''),
                    restaurant.get('address', '')
                )
            })

    # Sort by confidence (highest first)
    matches.sort(key=lambda x: x['confidence'], reverse=True)

    return matches[:3]  # Return top 3 matches

def _find_permit_matches(restaurant: Dict, houston_permits: List[Dict]) -> List[Dict]:
    """
    Find Houston permit matches for a restaurant using composite key approach.

    Args:
        restaurant: Restaurant lead data
        houston_permits: List of Houston permit records

    Returns:
        List[Dict]: Matching permit records with confidence scores
    """
    matches = []
    restaurant_name = restaurant.get('restaurant_name', '')

    if not restaurant_name:
        return matches

    for permit_record in houston_permits:
        # Use composite similarity calculation to avoid chain collisions
        confidence = _calculate_composite_similarity(restaurant, permit_record, 'permit')

        # Additional checks for permit-specific matching
        applicant_name = permit_record.get('buyer_or_applicant', '').lower().strip()
        project_desc = permit_record.get('desc', '').lower().strip()
        restaurant_name_lower = restaurant_name.lower().strip()

        # Boost confidence for direct name matches in permit fields
        direct_match_boost = 0.0
        match_reasons = ['composite_similarity']

        if restaurant_name_lower in applicant_name:
            direct_match_boost += 0.2
            match_reasons.append('name_in_applicant')

        if restaurant_name_lower in project_desc:
            direct_match_boost += 0.15
            match_reasons.append('name_in_description')

        # Check for restaurant-related keywords in permit description
        restaurant_keywords = ['restaurant', 'bar', 'cafe', 'diner', 'grill', 'kitchen', 'food', 'hospitality']
        has_restaurant_keywords = any(keyword in project_desc for keyword in restaurant_keywords)
        if has_restaurant_keywords:
            direct_match_boost += 0.1
            match_reasons.append('restaurant_keywords')

        # Final confidence with permit-specific boosts
        final_confidence = min(confidence + direct_match_boost, 1.0)

        # Threshold for considering a match
        if final_confidence >= 0.4:  # Lower threshold for permits as they're less specific
            matches.append({
                'permit': permit_record,
                'confidence': round(final_confidence, 3),
                'match_type': ', '.join(match_reasons),
                'composite_key': _create_composite_key(
                    restaurant_name,
                    restaurant.get('city', ''),
                    restaurant.get('address', '')
                )
            })

    # Sort by confidence (highest first)
    matches.sort(key=lambda x: x['confidence'], reverse=True)

    return matches[:3]  # Return top 3 matches

def _calculate_government_score(tabc_matches: List[Dict], permit_matches: List[Dict]) -> float:
    """
    Calculate an overall government data confidence score.

    Args:
        tabc_matches: List of TABC license matches
        permit_matches: List of permit matches

    Returns:
        float: Overall confidence score (0.0-1.0)
    """
    # Base score from having any matches
    has_tabc = len(tabc_matches) > 0
    has_permits = len(permit_matches) > 0

    base_score = 0.2 if has_tabc or has_permits else 0.0
    both_sources = 0.3 if has_tabc and has_permits else 0.0

    # Quality score from match confidence
    tabc_quality = max([m.get('confidence', 0) for m in tabc_matches] + [0]) * 0.25
    permit_quality = max([m.get('confidence', 0) for m in permit_matches] + [0]) * 0.25

    total_score = base_score + both_sources + tabc_quality + permit_quality

    return min(total_score, 1.0)  # Cap at 1.0

def get_matching_summary(restaurants: List[Dict]) -> Dict[str, Any]:
    """
    Generate a summary of government data matching results.

    Args:
        restaurants: List of restaurants with government data matches

    Returns:
        Dict: Summary statistics
    """
    total_restaurants = len(restaurants)

    restaurants_with_tabc = sum(1 for r in restaurants if r.get('tabc_matches'))
    restaurants_with_permits = sum(1 for r in restaurants if r.get('permit_matches'))
    restaurants_with_both = sum(1 for r in restaurants
                               if r.get('tabc_matches') and r.get('permit_matches'))

    total_tabc_matches = sum(len(r.get('tabc_matches', [])) for r in restaurants)
    total_permit_matches = sum(len(r.get('permit_matches', [])) for r in restaurants)

    avg_gov_score = sum(r.get('government_data_score', 0) for r in restaurants) / total_restaurants

    return {
        'total_restaurants': total_restaurants,
        'restaurants_with_tabc': restaurants_with_tabc,
        'restaurants_with_permits': restaurants_with_permits,
        'restaurants_with_both': restaurants_with_both,
        'total_tabc_matches': total_tabc_matches,
        'total_permit_matches': total_permit_matches,
        'average_government_score': round(avg_gov_score, 3),
        'coverage_percentage': round((restaurants_with_tabc + restaurants_with_permits) / (total_restaurants * 2) * 100, 1)
    }
