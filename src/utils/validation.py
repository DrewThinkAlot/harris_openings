"""
Government Data Validation and Quality Assurance

Provides robust validation for government data sources, handling edge cases,
data inconsistencies, and quality assurance checks.
"""
import re
import phonenumbers
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass
import hashlib
from src.utils.logging import get_logger

log = get_logger("validation")

@dataclass
class ValidationResult:
    """Result of data validation."""
    is_valid: bool
    score: float  # 0.0 to 1.0
    issues: List[str]
    warnings: List[str]
    suggestions: List[str]

class GovernmentDataValidator:
    """
    Comprehensive validator for government data quality and consistency.
    """

    def __init__(self):
        # Validation patterns
        self.phone_pattern = re.compile(r'[\(\)\-\.\s\d]+')
        self.email_pattern = re.compile(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$')
        self.zip_pattern = re.compile(r'^\d{5}(-\d{4})?$')
        self.license_pattern = re.compile(r'^[A-Z]{1,3}\d{4,8}$')

        # Business name indicators
        self.business_keywords = {
            'restaurant', 'bar', 'grill', 'cafe', 'diner', 'bistro', 'tavern',
            'pub', 'lounge', 'kitchen', 'food', 'hospitality', 'catering'
        }

        log.info("✅ Government data validator initialized")

    def validate_tabc_record(self, record: Dict) -> ValidationResult:
        """
        Validate a TABC license record.

        Args:
            record: TABC license data to validate

        Returns:
            ValidationResult: Validation results with score and issues
        """
        issues = []
        warnings = []
        suggestions = []
        score = 1.0

        # Required fields check
        required_fields = ['trade_name', 'license_type', 'status']
        for field in required_fields:
            if not record.get(field):
                issues.append(f"Missing required field: {field}")
                score -= 0.3

        # License type validation
        license_type = record.get('license_type', '')
        valid_types = ['MB', 'BG', 'BE']
        if license_type and license_type not in valid_types:
            issues.append(f"Invalid license type: {license_type}")
            score -= 0.2

        # Business name validation
        trade_name = record.get('trade_name', '')
        if trade_name:
            # Check for suspicious patterns
            if len(trade_name) < 3:
                warnings.append("Business name suspiciously short")
                score -= 0.1

            if trade_name.isupper():
                suggestions.append("Consider mixed case for business name")

            # Check if it's actually a restaurant-related business
            name_lower = trade_name.lower()
            has_business_keywords = any(keyword in name_lower for keyword in self.business_keywords)
            if not has_business_keywords:
                warnings.append("Business name doesn't contain typical restaurant keywords")
                score -= 0.1
        else:
            issues.append("Missing trade name")
            score -= 0.3

        # Address validation
        location = record.get('location_address', '')
        if location:
            if len(location) < 10:
                warnings.append("Address seems incomplete")
                score -= 0.05
        else:
            warnings.append("Missing location address")
            score -= 0.1

        # City validation
        city = record.get('city', '')
        if city and city.lower() not in ['houston', 'harris']:
            warnings.append(f"City '{city}' may be outside Harris County")
            score -= 0.05

        # Status validation
        status = record.get('status', '')
        if status and 'pending' not in status.lower():
            warnings.append(f"Unexpected status: {status}")
            score -= 0.05

        # Date validation
        status_date = record.get('status_date', '')
        if status_date:
            try:
                if isinstance(status_date, str):
                    datetime.fromisoformat(status_date.replace('Z', '+00:00'))
            except ValueError:
                warnings.append("Invalid date format")
                score -= 0.05

        # Final score bounds
        score = max(0.0, min(1.0, score))

        return ValidationResult(
            is_valid=len(issues) == 0,
            score=score,
            issues=issues,
            warnings=warnings,
            suggestions=suggestions
        )

    def validate_permit_record(self, record: Dict) -> ValidationResult:
        """
        Validate a Houston permit record.

        Args:
            record: Permit data to validate

        Returns:
            ValidationResult: Validation results with score and issues
        """
        issues = []
        warnings = []
        suggestions = []
        score = 1.0

        # Required fields check
        required_fields = ['project_no', 'job_addr', 'buyer_or_applicant']
        for field in required_fields:
            if not record.get(field):
                issues.append(f"Missing required field: {field}")
                score -= 0.3

        # Project number validation
        project_no = record.get('project_no', '')
        if project_no and not re.match(r'^[A-Z]{1,3}\d{4,8}$', project_no):
            warnings.append("Project number format may be unusual")
            score -= 0.05

        # Address validation
        job_addr = record.get('job_addr', '')
        if job_addr:
            # Check for Houston address indicators
            addr_lower = job_addr.lower()
            if 'houston' not in addr_lower and 'tx' not in addr_lower:
                warnings.append("Address may not be in Houston area")
                score -= 0.1
        else:
            issues.append("Missing job address")
            score -= 0.3

        # Description validation
        desc = record.get('desc', '')
        if desc:
            desc_lower = desc.lower()
            has_restaurant_keywords = any(keyword in desc_lower for keyword in self.business_keywords)

            if not has_restaurant_keywords:
                warnings.append("Description doesn't contain restaurant-related keywords")
                score -= 0.2
                suggestions.append("Verify if this permit is actually for a restaurant")
        else:
            warnings.append("Missing project description")
            score -= 0.1

        # Applicant validation
        applicant = record.get('buyer_or_applicant', '')
        if applicant:
            if len(applicant) < 3:
                warnings.append("Applicant name suspiciously short")
                score -= 0.05
        else:
            warnings.append("Missing applicant information")
            score -= 0.1

        # Cost validation
        est_cost = record.get('est_cost', '')
        if est_cost:
            try:
                # Remove common formatting
                clean_cost = re.sub(r'[$,]', '', str(est_cost))
                cost_float = float(clean_cost)

                if cost_float <= 0:
                    warnings.append("Estimated cost is zero or negative")
                    score -= 0.05
                elif cost_float > 10000000:  # Over $10M
                    warnings.append("Extremely high estimated cost - verify accuracy")
                    score -= 0.05

            except (ValueError, TypeError):
                warnings.append("Invalid estimated cost format")
                score -= 0.05

        # Date validation
        sold_date = record.get('sold_date', '')
        if sold_date:
            try:
                if isinstance(sold_date, str):
                    parsed_date = datetime.fromisoformat(sold_date.replace('Z', '+00:00'))
                    # Check if date is reasonable (not in future, not too old)
                    now = datetime.now()
                    if parsed_date > now + timedelta(days=1):
                        warnings.append("Permit sold date is in the future")
                        score -= 0.1
                    elif parsed_date < now - timedelta(days=365*2):  # Over 2 years old
                        warnings.append("Permit sold date is very old")
                        score -= 0.05
            except ValueError:
                warnings.append("Invalid sold date format")
                score -= 0.05

        # Final score bounds
        score = max(0.0, min(1.0, score))

        return ValidationResult(
            is_valid=len(issues) == 0,
            score=score,
            issues=issues,
            warnings=warnings,
            suggestions=suggestions
        )

    def validate_restaurant_lead(self, lead: Dict) -> ValidationResult:
        """
        Validate a restaurant lead from web scraping.

        Args:
            lead: Restaurant lead data to validate

        Returns:
            ValidationResult: Validation results with score and issues
        """
        issues = []
        warnings = []
        suggestions = []
        score = 1.0

        # Required fields check
        if not lead.get('restaurant_name'):
            issues.append("Missing restaurant name")
            score -= 0.4

        # Opening date validation
        opening_date = lead.get('opening_date', '')
        if opening_date:
            try:
                parsed_date = datetime.fromisoformat(opening_date)
                now = datetime.now()

                # Check if date is in the future
                if parsed_date < now:
                    warnings.append("Opening date is in the past")
                    score -= 0.2

                # Check if date is within reasonable range
                six_months_future = now + timedelta(days=180)
                if parsed_date > six_months_future:
                    warnings.append("Opening date is more than 6 months in future")
                    score -= 0.1

            except ValueError:
                issues.append("Invalid opening date format")
                score -= 0.3
        else:
            warnings.append("Missing opening date")
            score -= 0.2

        # Contact validation
        emails = lead.get('emails', [])
        phones = lead.get('phones', [])

        if not emails and not phones:
            warnings.append("No contact information found")
            score -= 0.3

        # Email validation
        valid_emails = []
        for email in emails:
            if self.email_pattern.match(email):
                valid_emails.append(email)
            else:
                warnings.append(f"Invalid email format: {email}")

        if len(valid_emails) != len(emails):
            score -= 0.05

        # Phone validation
        valid_phones = []
        for phone in phones:
            try:
                # Try to parse as US phone number
                parsed = phonenumbers.parse(phone, 'US')
                if phonenumbers.is_valid_number(parsed):
                    valid_phones.append(phone)
                else:
                    warnings.append(f"Invalid phone number: {phone}")
            except phonenumbers.NumberParseException:
                warnings.append(f"Unparseable phone number: {phone}")

        if len(valid_phones) != len(phones):
            score -= 0.05

        # URL validation
        source_url = lead.get('source_url', '')
        if source_url:
            if not source_url.startswith(('http://', 'https://')):
                warnings.append("Source URL missing protocol")
                score -= 0.05
        else:
            warnings.append("Missing source URL")
            score -= 0.1

        # City validation for Harris County
        city = lead.get('city', '').lower()
        harris_cities = ['houston', 'pasadena', 'baytown', 'bellaire', 'west university place',
                        'south houston', 'deer park', 'la porte', 'galveston', 'humble', 'spring',
                        'katy', 'tomball', 'sugar land']

        if city and city not in harris_cities:
            warnings.append(f"City '{city}' may not be in Harris County area")
            score -= 0.1

        # Final score bounds
        score = max(0.0, min(1.0, score))

        return ValidationResult(
            is_valid=len(issues) == 0,
            score=score,
            issues=issues,
            warnings=warnings,
            suggestions=suggestions
        )

    def sanitize_text(self, text: str, max_length: int = 1000) -> str:
        """
        Sanitize text input for safe processing.

        Args:
            text: Text to sanitize
            max_length: Maximum allowed length

        Returns:
            str: Sanitized text
        """
        if not text:
            return ""

        # Remove excessive whitespace
        text = re.sub(r'\s+', ' ', text.strip())

        # Truncate if too long
        if len(text) > max_length:
            text = text[:max_length] + "..."

        # Remove potentially harmful characters
        text = re.sub(r'[<>\{\}\[\]]', '', text)

        return text

    def normalize_phone(self, phone: str) -> Optional[str]:
        """
        Normalize phone number to standard format.

        Args:
            phone: Phone number to normalize

        Returns:
            Optional[str]: Normalized phone number or None if invalid
        """
        if not phone:
            return None

        try:
            # Parse and format as US number
            parsed = phonenumbers.parse(phone, 'US')
            if phonenumbers.is_valid_number(parsed):
                return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.NATIONAL)
        except phonenumbers.NumberParseException:
            pass

        return None

    def normalize_address(self, address: str) -> str:
        """
        Normalize address format.

        Args:
            address: Address to normalize

        Returns:
            str: Normalized address
        """
        if not address:
            return ""

        # Capitalize words
        normalized = address.title()

        # Fix common abbreviations
        replacements = {
            ' St ': ' Street ',
            ' Ave ': ' Avenue ',
            ' Blvd ': ' Boulevard ',
            ' Rd ': ' Road ',
            ' Ln ': ' Lane ',
            ' Dr ': ' Drive ',
            ' Pl ': ' Place ',
            ' Ct ': ' Court ',
            ' Tx ': ' TX ',
            ' Usa': ' USA'
        }

        for old, new in replacements.items():
            normalized = normalized.replace(old, new)

        return normalized.strip()

    def calculate_data_quality_score(self, validation_results: List[ValidationResult]) -> float:
        """
        Calculate overall data quality score from multiple validation results.

        Args:
            validation_results: List of validation results

        Returns:
            float: Overall quality score (0.0-1.0)
        """
        if not validation_results:
            return 0.0

        # Weight different types of validation
        weights = {
            'tabc': 0.4,
            'permit': 0.4,
            'restaurant': 0.2
        }

        total_score = 0.0
        total_weight = 0.0

        for result in validation_results:
            # Determine result type based on content
            if 'license' in str(result).lower():
                weight = weights['tabc']
            elif 'permit' in str(result).lower():
                weight = weights['permit']
            else:
                weight = weights['restaurant']

            total_score += result.score * weight
            total_weight += weight

        return total_score / total_weight if total_weight > 0 else 0.0

# Global validator instance
_validator_instance = None

def get_validator() -> GovernmentDataValidator:
    """Get the global validator instance."""
    global _validator_instance
    if _validator_instance is None:
        _validator_instance = GovernmentDataValidator()
    return _validator_instance

# Convenience functions
def validate_tabc_record(record: Dict) -> ValidationResult:
    """Validate a TABC record."""
    validator = get_validator()
    return validator.validate_tabc_record(record)

def validate_permit_record(record: Dict) -> ValidationResult:
    """Validate a permit record."""
    validator = get_validator()
    return validator.validate_permit_record(record)

def validate_restaurant_lead(lead: Dict) -> ValidationResult:
    """Validate a restaurant lead."""
    validator = get_validator()
    return validator.validate_restaurant_lead(lead)

def sanitize_text(text: str, max_length: int = 1000) -> str:
    """Sanitize text input."""
    validator = get_validator()
    return validator.sanitize_text(text, max_length)

def normalize_phone(phone: str) -> Optional[str]:
    """Normalize phone number."""
    validator = get_validator()
    return validator.normalize_phone(phone)

def normalize_address(address: str) -> str:
    """Normalize address."""
    validator = get_validator()
    return validator.normalize_address(address)
