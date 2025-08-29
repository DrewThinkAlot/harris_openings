import pandas as pd
import os
import csv
from typing import List, Dict, Any

def _normalize_row_data(row: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize row data to handle lists and other non-string types safely"""
    normalized = {}

    for key, value in row.items():
        if value is None:
            normalized[key] = ""
        elif isinstance(value, list):
            # Convert lists to comma-separated strings
            normalized[key] = ", ".join(str(item) for item in value if item is not None)
        elif isinstance(value, (int, float)):
            normalized[key] = str(value)
        elif isinstance(value, bool):
            normalized[key] = "Yes" if value else "No"
        else:
            # Convert to string and handle encoding issues
            try:
                normalized[key] = str(value)
            except Exception:
                normalized[key] = f"Error converting: {type(value)}"

    return normalized

def _get_csv_headers(rows: List[Dict[str, Any]]) -> List[str]:
    """Get all unique headers from the rows, maintaining consistent order"""
    headers = set()
    for row in rows:
        headers.update(row.keys())

    # Sort headers for consistency, but prioritize important fields
    priority_headers = [
        'restaurant_name', 'opening_date', 'city', 'emails', 'phones',
        'source_url', 'contact_source', 'quality_score', 'quality_level'
    ]

    sorted_headers = []
    for header in priority_headers:
        if header in headers:
            sorted_headers.append(header)
            headers.remove(header)

    # Add remaining headers alphabetically
    sorted_headers.extend(sorted(headers))

    return sorted_headers

def to_csv(rows: List[Dict[str, Any]], path: str, use_pandas: bool = True):
    """
    Write rows to CSV with robust error handling and list field support

    Args:
        rows: List of dictionaries to write
        path: Output file path
        use_pandas: Whether to use pandas (True) or built-in csv module (False)
    """
    if not rows:
        print(f"Warning: No rows to write to {path}")
        return

    # Ensure output directory exists
    os.makedirs(os.path.dirname(path), exist_ok=True)

    try:
        if use_pandas:
            # Normalize data for pandas
            normalized_rows = [_normalize_row_data(row) for row in rows]
            df = pd.DataFrame(normalized_rows)
            df.to_csv(path, index=False, encoding='utf-8')
        else:
            # Use built-in csv module for more control
            normalized_rows = [_normalize_row_data(row) for row in rows]
            headers = _get_csv_headers(normalized_rows)

            with open(path, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.DictWriter(csvfile, fieldnames=headers)
                writer.writeheader()

                for row in normalized_rows:
                    # Ensure all headers are present in the row
                    complete_row = {header: row.get(header, "") for header in headers}
                    writer.writerow(complete_row)

        print(f"Successfully wrote {len(rows)} rows to {path}")

    except Exception as e:
        print(f"Error writing to {path}: {e}")
        # Fallback: try with basic csv writer
        try:
            headers = _get_csv_headers(rows)
            with open(path, 'w', newline='', encoding='utf-8') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow(headers)

                for row in rows:
                    # Convert each row to match headers
                    csv_row = []
                    for header in headers:
                        value = row.get(header, "")
                        if isinstance(value, list):
                            csv_row.append(", ".join(str(v) for v in value))
                        else:
                            csv_row.append(str(value) if value is not None else "")
                    writer.writerow(csv_row)

            print(f"Fallback: Successfully wrote {len(rows)} rows to {path}")
        except Exception as fallback_error:
            print(f"Fallback also failed: {fallback_error}")
            raise
