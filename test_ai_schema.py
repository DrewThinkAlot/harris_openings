#!/usr/bin/env python3
"""
Test script to verify AI schema matching works correctly
"""
from src.agents import create_hybrid_agents
from crewai import Task, Crew
from src.models import ValidationResult
import json

def test_ai_schema():
    # Test with a simple candidate
    test_candidate = [{
        'key': 'test123abc',
        'restaurant_name': 'Test Restaurant',
        'city': 'Houston',
        'source_url': 'https://example.com',
        'markdown': 'Test Restaurant is opening soon in Houston',
        'emails': [],
        'phones': []
    }]

    print('🤖 Testing updated AI schema matching...')
    quality_agent, _ = create_hybrid_agents()

    validation_task = Task(
        description=f"""
        You are a conservative restaurant opening validator. Analyze this candidate
        and return STRICT JSON with EXACT field names. Do NOT add or remove fields.

        EXACT JSON SCHEMA REQUIRED:
        {{
            "results": [
                {{
                    "key": "string (from candidate data)",
                    "canonical_name": "string (standardized restaurant name)",
                    "window_label": "IN_30_60 | LT_30 | GT_60 | UNKNOWN | CONFLICTING",
                    "normalized_date": "YYYY-MM-DD or null",
                    "p_open_30_60": 0.0-1.0,
                    "signals": {{
                        "explicit_date": true/false,
                        "opening_soon": true/false,
                        "hiring": true/false,
                        "soft_open": true/false
                    }},
                    "evidence": [
                        {{
                            "quote": "verbatim text quote 6-240 chars",
                            "source_url": "url string or null"
                        }}
                    ],
                    "reasons": "string under 200 characters",
                    "aka": ["array of alternative names"] or null,
                    "address_guess": "inferred address" or null,
                    "domain_guess": "official website domain" or null
                }}
            ]
        }}

        CANDIDATE TO ANALYZE:
        {json.dumps(test_candidate, indent=2)}

        REQUIREMENTS:
        1. Use EXACT field names shown above
        2. Each result must have ALL fields shown
        3. evidence array must have at least 1 item
        4. signals must be an object with boolean values
        5. Keep reasons under 200 characters
        6. Use candidate's key field exactly as provided

        Return ONLY the JSON object - no additional text.
        """,
        agent=quality_agent,
        expected_output="Valid JSON with exact ValidationResult schema"
    )

    validation_crew = Crew(
        agents=[quality_agent],
        tasks=[validation_task],
        verbose=False
    )

    ai_result = validation_crew.kickoff()
    result_text = str(ai_result)

    print('🔍 AI Response:')
    print(result_text)
    print()

    # Try to parse the JSON
    try:
        json_start = result_text.find('{')
        json_end = result_text.rfind('}') + 1
        if json_start >= 0 and json_end > json_start:
            json_content = result_text[json_start:json_end]
            parsed_data = json.loads(json_content)
            print('✅ JSON parsing successful!')

            if 'results' in parsed_data:
                result_data = parsed_data['results'][0]
                print('📋 Parsed result keys:', list(result_data.keys()))

                # Try to validate with Pydantic
                try:
                    validation_result = ValidationResult(**result_data)
                    print('🎯 Pydantic validation SUCCESSFUL!')
                    print('📊 Result:', validation_result.dict())
                    return True
                except Exception as e:
                    print('❌ Pydantic validation failed:', str(e))
                    return False
            else:
                print('❌ No "results" key found in response')
                return False
        else:
            print('❌ No JSON found in response')
            return False

    except Exception as e:
        print('❌ JSON parsing failed:', str(e))
        return False

if __name__ == "__main__":
    test_ai_schema()
