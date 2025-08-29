from crewai import Agent, Crew, Task
from crewai.tools import BaseTool
from crewai_tools import FirecrawlSearchTool, FirecrawlScrapeWebsiteTool
from dotenv import load_dotenv
from src.config import settings
from src.utils.logging import get_logger
from src.firecrawl_client import search as open_source_search, scrape as open_source_scrape
from src.models import ValidationResult, ValidationBatch, Evidence, ContactResult, EnrichmentResult
import json
from typing import Dict, List, Any
from datetime import datetime
import hashlib

# Load environment variables
load_dotenv()

log = get_logger("crewai")

# Custom Open Source Tools for CrewAI
class OpenSourceSearchTool(BaseTool):
    name: str = "Open Source Web Search"
    description: str = "Search the web using Google for restaurant information"

    def _run(self, query: str) -> str:
        """Search using our open source scraper"""
        log.info(f"🔍 OpenSourceSearchTool searching: {query}")
        try:
            results = open_source_search(query, limit=10)
            search_results = []

            for result in results.web:
                search_results.append({
                    "title": result.title,
                    "url": result.url,
                    "snippet": result.snippet or result.description
                })

            return json.dumps(search_results, indent=2)
        except Exception as e:
            log.error(f"OpenSourceSearchTool failed: {e}")
            return f"Search failed: {e}"

class OpenSourceScrapeTool(BaseTool):
    name: str = "Open Source Web Scraper"
    description: str = "Scrape website content for restaurant and contact information"

    def _run(self, url: str) -> str:
        """Scrape using our open source scraper"""
        log.info(f"📄 OpenSourceScrapeTool scraping: {url}")
        try:
            scraped_data = open_source_scrape(url)

            # Format the results for the agent
            result = {
                "title": scraped_data.get("title", ""),
                "content": scraped_data.get("markdown", "")[:2000],  # Limit content length
                "restaurant_name": scraped_data.get("restaurant_name", "Not found"),
                "opening_date": scraped_data.get("opening_date", "Not found"),
                "city": scraped_data.get("city", "Not found"),
                "emails": scraped_data.get("emails", []),
                "phones": scraped_data.get("phones", []),
                "url": url
            }

            return json.dumps(result, indent=2)
        except Exception as e:
            log.error(f"OpenSourceScrapeTool failed: {e}")
            return f"Scraping failed: {e}"

def build_agents():
    """Build CrewAI agents with Ollama configuration and open source tools"""
    llm_config = f"ollama/{settings.ollama_model}" if settings.use_ollama else None

    # Initialize our custom open source tools
    search_tool = OpenSourceSearchTool()
    scrape_tool = OpenSourceScrapeTool()

    lead_finder = Agent(
        role="Lead Finder",
        goal="Find Harris County restaurants opening soon.",
        backstory="You are an expert at finding new restaurant openings in Harris County, TX. You use web search tools to discover restaurants that are planning to open in the next 30-60 days. You analyze search results to identify promising leads and extract relevant information about upcoming restaurant openings.",
        tools=[search_tool, scrape_tool],
        verbose=settings.crew_verbose,
        memory=settings.crew_memory,
        llm=llm_config
    )
    date_qualifier = Agent(
        role="Date Qualifier",
        goal="Normalize opening dates and keep only +30 to +60 days from today.",
        backstory="You are a date parsing specialist who extracts and normalizes opening dates from various formats. You ensure only restaurants opening in the next 30-60 days are included in the final list. You handle ambiguous dates like 'October 2025', 'mid-September', 'in 2 weeks', etc.",
        tools=[],
        verbose=settings.crew_verbose,
        memory=settings.crew_memory,
        llm=llm_config
    )
    owner_hunter = Agent(
        role="Owner Hunter",
        goal="Resolve official sites and extract owner/PR contacts.",
        backstory="You are a contact information specialist who finds official restaurant websites and extracts owner names, email addresses, phone numbers, and PR contact information from web pages. You analyze content to identify key decision-makers and contact points.",
        tools=[scrape_tool],
        verbose=settings.crew_verbose,
        memory=settings.crew_memory,
        llm=llm_config
    )
    return lead_finder, date_qualifier, owner_hunter

def create_crew_agents():
    """Create crew with all agents for collaborative workflow"""
    agents = build_agents()
    
    # Create tasks for each agent
    lead_finding_task = Task(
        description="""
        Search for restaurants opening in Harris County, TX in the next 30-60 days.
        Look for terms like "coming soon", "soft opening", "grand opening", "opening in [month]".
        Focus on Houston and surrounding suburbs. Return a list of potential restaurant openings.
        """,
        agent=agents[0],  # Lead Finder
        expected_output="List of restaurants with names, locations, and preliminary opening dates"
    )
    
    date_qualification_task = Task(
        description="""
        Take the list of potential restaurant openings and verify/normalize their opening dates.
        Only keep restaurants that are confirmed to open between 30-60 days from today.
        Parse dates from various formats and ensure accuracy.
        """,
        agent=agents[1],  # Date Qualifier
        expected_output="Filtered list with confirmed opening dates in ISO format"
    )
    
    contact_extraction_task = Task(
        description="""
        For each confirmed restaurant opening, find their official website and extract:
        - Owner names
        - Email addresses  
        - Phone numbers
        - PR contact information
        Use web scraping tools to gather this contact information.
        """,
        agent=agents[2],  # Owner Hunter
        expected_output="Restaurant list with complete contact information"
    )
    
    # Create crew
    crew = Crew(
        agents=agents,
        tasks=[lead_finding_task, date_qualification_task, contact_extraction_task],
        verbose=settings.crew_verbose,
        memory=settings.crew_memory
    )
    
    return crew

def run_crew_pipeline():
    """Run the full CrewAI pipeline"""
    log.info("Starting CrewAI pipeline...")

    try:
        crew = create_crew_agents()
        result = crew.kickoff()

        log.info("CrewAI pipeline completed successfully")
        return result

    except Exception as e:
        log.error(f"CrewAI pipeline failed: {e}")
        raise

class QualityScorerAgent(Agent):
    """AI agent that validates and scores restaurant leads"""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

class DataEnrichmentAgent(Agent):
    """AI agent that enhances contact data and finds missing information"""
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

def create_hybrid_agents():
    """Create specialized agents for hybrid pipeline validation"""
    llm_config = f"ollama/{settings.ollama_model}" if settings.use_ollama else None

    # Quality scorer validates Direct API results with strict guardrails
    quality_scorer = QualityScorerAgent(
        role="Conservative Validation Specialist",
        goal="Validate restaurant leads with evidence-based JSON output",
        backstory="""You are a conservative validator who operates only on provided text evidence.
        You NEVER guess or invent information. You provide 1-3 short evidence quotes with URLs for every decision.
        You return STRICT JSON matching the ValidationResult schema. You set temperature=0 for deterministic validation.
        If no explicit date is found, you return normalized_date=null and window_label=UNKNOWN.""",
        tools=[],
        verbose=settings.crew_verbose,
        memory=settings.crew_memory,
        temperature=0.0,  # Deterministic validation
        max_tokens=1000,  # Reasonable token limit
        llm=llm_config
    )

    # Data enrichment agent finds additional contacts and info with guardrails
    enrichment_agent = DataEnrichmentAgent(
        role="Evidence-Based Contact Extractor",
        goal="Extract contact information with source URLs and confidence scores",
        backstory="""You are a conservative contact extractor who NEVER invents information.
        You only extract contacts found in the provided scraped content.
        Every contact MUST have a source_url from where it was found.
        You assign confidence scores based on context (owner > GM > info@).
        You include evidence quotes showing where each contact was found.
        You return STRICT JSON matching the enrichment schema.""",
        tools=[OpenSourceScrapeTool()],
        verbose=settings.crew_verbose,
        memory=settings.crew_memory,
        temperature=0.2,  # Low creativity for factual extraction
        max_tokens=800,  # Reasonable token limit
        llm=llm_config
    )

    return quality_scorer, enrichment_agent

def candidate_key(candidate: Dict[str, Any]) -> str:
    """Generate a deterministic key for candidate deduplication"""
    name = candidate.get('restaurant_name', '').strip().lower()
    city = candidate.get('city', '').strip().lower()
    source = candidate.get('source_url', '').strip().lower()

    # Create composite key
    key_parts = [name, city]
    if source:
        key_parts.append(source)

    key_string = '|'.join(key_parts)
    return hashlib.md5(key_string.encode()).hexdigest()[:12]


def parse_natural_language_response(response_text: str, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Parse AI natural language response into structured ValidationResult data

    Args:
        response_text: The AI's natural language response
        candidates: Original candidate data to match against

    Returns:
        List of ValidationResult dictionaries
    """
    import re
    from src.models import Evidence

    results = []

    # Create mapping of restaurant names to candidate keys
    name_to_key = {}
    name_to_candidate = {}
    for c in candidates:
        key = candidate_key(c)
        name = c.get('restaurant_name', '').strip()
        name_to_key[name] = key
        name_to_candidate[name] = c

    # Parse each candidate's information from the response
    for candidate in candidates:
        candidate_name = candidate.get('restaurant_name', '').strip()

        # Extract window label
        window_label = "UNKNOWN"
        if "GT_60" in response_text and candidate_name in response_text:
            window_label = "GT_60"
        elif "IN_30_60" in response_text and candidate_name in response_text:
            window_label = "IN_30_60"
        elif "LT_30" in response_text and candidate_name in response_text:
            window_label = "LT_30"

        # Extract probability
        p_open_30_60 = 0.5  # default
        prob_pattern = rf'{re.escape(candidate_name)}[^:]*:\s*(\d+\.?\d*)'
        prob_match = re.search(prob_pattern, response_text, re.IGNORECASE)
        if prob_match:
            try:
                p_open_30_60 = float(prob_match.group(1))
            except ValueError:
                pass

        # Extract signals
        signals = {}
        if "opening soon" in response_text.lower() and candidate_name in response_text:
            signals["opening_soon"] = True
        if "hiring" in response_text.lower() and candidate_name in response_text:
            signals["hiring"] = True
        if "soft open" in response_text.lower() and candidate_name in response_text:
            signals["soft_open"] = True
        if "explicit" in response_text.lower() and "date" in response_text.lower() and candidate_name in response_text:
            signals["explicit_date"] = True

        # Extract evidence quotes
        evidence = []
        url = candidate.get('source_url', '')

        # Look for evidence patterns in the response
        if candidate_name in response_text:
            # Create evidence from the AI's analysis
            evidence_quote = f"AI analysis indicates {candidate_name} has window label {window_label}"
            if url:
                evidence.append(Evidence(quote=evidence_quote, source_url=url))

        # Extract reasons
        reasons = "AI analysis completed"
        if candidate_name in response_text:
            # Try to find specific reasons for this candidate
            reason_patterns = [
                rf'{re.escape(candidate_name)}[^:]*:\s*([^\\n]+)',
                rf'{re.escape(candidate_name)}.*?(?=\\d\\.|\\n\\n|$)',
            ]
            for pattern in reason_patterns:
                match = re.search(pattern, response_text, re.IGNORECASE | re.DOTALL)
                if match:
                    reasons = match.group(1).strip()[:200]  # Limit to 200 chars
                    break

        # Create ValidationResult dict
        result_data = {
            "key": candidate_key(candidate),
            "canonical_name": candidate_name,
            "window_label": window_label,
            "normalized_date": None,  # AI said no explicit dates
            "p_open_30_60": p_open_30_60,
            "signals": signals,
            "evidence": [e.dict() for e in evidence] if evidence else [Evidence(quote="AI natural language analysis", source_url=url).dict()],
            "reasons": reasons
        }

        results.append(result_data)

    return results


def ai_validate_candidates(candidates: List[Dict[str, Any]]) -> Dict[str, ValidationResult]:
    """
    Use AI to validate and score Direct API candidates with structured output

    Returns:
        Dict mapping candidate_key to ValidationResult
    """
    if not candidates:
        log.info("No candidates to validate")
        return {}

    log.info(f"🤖 AI validating {len(candidates)} candidates with structured output...")

    try:
        quality_agent, _ = create_hybrid_agents()
        validation_results = {}

        # Process in batches to avoid overwhelming the AI
        batch_size = min(5, len(candidates))

        for i in range(0, len(candidates), batch_size):
            batch_candidates = candidates[i:i+batch_size]

            # Prepare structured candidate data
            candidate_data = []
            for c in batch_candidates:
                candidate_data.append({
                    "key": candidate_key(c),
                    "restaurant_name": c.get('restaurant_name', 'Unknown'),
                    "opening_date": c.get('opening_date', 'Unknown'),
                    "city": c.get('city', 'Unknown'),
                    "source_url": c.get('source_url', 'Unknown'),
                    "article_markdown": c.get('markdown', '')[:1000],  # Limit content
                    "emails": c.get('emails', []),
                    "phones": c.get('phones', [])
                })

            # AI Validation Task with strict schema
            validation_task = Task(
                description=f"""
                You are a conservative restaurant opening validator. Analyze these {len(candidate_data)} candidates
                and return STRICT JSON with EXACT field names. Do NOT add or remove fields.

                CANDIDATES TO ANALYZE:
                {json.dumps(candidate_data, indent=2)}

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

            # Create validation crew
            validation_crew = Crew(
                agents=[quality_agent],
                tasks=[validation_task],
                verbose=settings.crew_verbose
            )

            ai_result = validation_crew.kickoff()
            result_text = str(ai_result)

            # Parse and validate JSON response with enhanced parsing
            try:
                # First try to extract JSON directly
                json_start = result_text.find('{')
                json_end = result_text.rfind('}') + 1
                json_content = None

                if json_start >= 0 and json_end > json_start:
                    json_content = result_text[json_start:json_end]
                    try:
                        parsed_data = json.loads(json_content)
                        log.info("✅ Found direct JSON in AI response")

                        # Handle both single result and batch results
                        if 'results' in parsed_data:
                            batch_results = parsed_data['results']
                        else:
                            batch_results = [parsed_data]

                    except json.JSONDecodeError:
                        log.warning("Direct JSON parsing failed, trying enhanced parsing")
                        json_content = None

                # If no direct JSON, try to parse the natural language response
                if json_content is None:
                    log.info("🔄 Attempting to parse natural language AI response")
                    batch_results = parse_natural_language_response(result_text, batch_candidates)

                # Validate and create ValidationResult objects
                for result_data in batch_results:
                    try:
                        validation_result = ValidationResult(**result_data)
                        validation_results[validation_result.key] = validation_result
                        log.debug(f"✅ Validated candidate {validation_result.canonical_name}")
                    except Exception as parse_error:
                        log.warning(f"Failed to parse validation result: {parse_error}")
                        continue

            except Exception as e:
                log.error(f"Failed to parse AI validation response: {e}")
                # Fallback: create basic validation results
                for c in batch_candidates:
                    key = candidate_key(c)
                    validation_results[key] = ValidationResult(
                        key=key,
                        canonical_name=c.get('restaurant_name', 'Unknown'),
                        window_label="UNKNOWN",
                        p_open_30_60=0.5,
                        signals={},
                        evidence=[Evidence(quote="AI validation failed - using fallback", source_url=None)],
                        reasons="AI parsing failed, using conservative defaults"
                    )

        log.info(f"✅ AI validation complete for {len(validation_results)} candidates")
        return validation_results

    except Exception as e:
        log.error(f"AI validation failed completely: {e}")
        # Return fallback results for all candidates
        fallback_results = {}
        for c in candidates:
            key = candidate_key(c)
            fallback_results[key] = ValidationResult(
                key=key,
                canonical_name=c.get('restaurant_name', 'Unknown'),
                window_label="UNKNOWN",
                p_open_30_60=0.3,
                signals={},
                evidence=[Evidence(quote="System error - fallback validation", source_url=None)],
                reasons="AI system error, low confidence score applied"
            )
        return fallback_results


def compute_priority(validation_result: ValidationResult, government_score: float = 0.0) -> float:
    """
    Compute composite priority score from ValidationResult and government data

    Args:
        validation_result: AI validation result
        government_score: Score from government data matching (0.0-1.0)

    Returns:
        Priority score (0.0-1.0) for lead ranking
    """
    s = validation_result.p_open_30_60

    # Signal boosts
    signals = validation_result.signals
    if signals.get("explicit_date"):
        s += 0.15
    if signals.get("hiring"):
        s += 0.10
    if signals.get("opening_soon"):
        s += 0.08
    if signals.get("soft_open"):
        s += 0.05

    # Government data boost
    s += 0.20 * government_score

    # Evidence quality boost
    evidence_count = len(validation_result.evidence)
    if evidence_count >= 3:
        s += 0.05
    elif evidence_count >= 2:
        s += 0.03

    # Window label adjustments
    if validation_result.window_label == "IN_30_60":
        s += 0.10
    elif validation_result.window_label == "CONFLICTING":
        s -= 0.10  # Penalize conflicting information

    # Clamp to valid range
    return max(0.0, min(1.0, s))


def ai_enrich_contacts(candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Use AI to find additional contact information with structured two-phase approach"""
    if not candidates:
        return candidates

    log.info(f"🤖 AI enriching contact data for {len(candidates)} candidates...")

    try:
        _, enrichment_agent = create_hybrid_agents()
        enriched_candidates = []

        for candidate in candidates[:5]:  # Limit for processing time
            if not candidate.get('source_url'):
                enriched_candidates.append(candidate)
                continue

            # Phase 1: Create search plan
            plan_task = Task(
                description=f"""
                Create a systematic search plan for finding contacts at this restaurant:

                Restaurant: {candidate.get('restaurant_name', 'Unknown')}
                Website: {candidate.get('source_url', 'None')}
                Current Contacts: {', '.join(candidate.get('emails', []) + candidate.get('phones', []))}

                Generate a JSON search plan with target URLs to scrape:
                {{
                    "targets": [
                        {{"url": "/contact", "purpose": "official contact page"}},
                        {{"url": "/press", "purpose": "press releases"}},
                        {{"url": "/about", "purpose": "about us page"}},
                        {{"url": "/", "purpose": "homepage footer"}},
                        {{"url": "/menu", "purpose": "menu page"}},
                        {{"url": "/careers", "purpose": "hiring page"}}
                    ]
                }}

                Focus on official site URLs only. Return valid JSON.
                """,
                agent=enrichment_agent,
                expected_output="JSON search plan"
            )

            # Execute plan creation
            plan_crew = Crew(agents=[enrichment_agent], tasks=[plan_task], verbose=settings.crew_verbose)
            plan_result = plan_crew.kickoff()
            plan_text = str(plan_result)

            # Parse search plan
            search_targets = []
            try:
                json_start = plan_text.find('{')
                json_end = plan_text.rfind('}') + 1
                if json_start >= 0:
                    plan_json = json.loads(plan_text[json_start:json_end])
                    search_targets = plan_json.get('targets', [])
            except:
                # Fallback to basic targets
                search_targets = [
                    {"url": "/contact", "purpose": "contact page"},
                    {"url": "/about", "purpose": "about page"},
                    {"url": "/", "purpose": "homepage"}
                ]

            # Phase 2: Execute search and extract contacts
            scraped_content = []
            for target in search_targets[:3]:  # Limit to 3 targets
                try:
                    url = f"{candidate['source_url'].rstrip('/')}{target['url']}"
                    scraped = open_source_scrape(url)
                    if scraped and scraped.get('markdown'):
                        scraped_content.append({
                            'url': url,
                            'content': scraped['markdown'][:2000],  # Limit content
                            'purpose': target['purpose']
                        })
                except Exception as e:
                    log.debug(f"Failed to scrape {target['url']}: {e}")
                    continue

            if not scraped_content:
                # Fallback: try original URL
                try:
                    scraped = open_source_scrape(candidate['source_url'])
                    if scraped and scraped.get('markdown'):
                        scraped_content.append({
                            'url': candidate['source_url'],
                            'content': scraped['markdown'][:2000],
                            'purpose': 'original site'
                        })
                except Exception as e:
                    log.debug(f"Failed to scrape original URL: {e}")

            # Phase 3: Extract and rank contacts
            extraction_task = Task(
                description=f"""
                Extract contact information from these scraped pages and return STRICT JSON:

                SCRAPED CONTENT:
                {json.dumps(scraped_content, indent=2)}

                REQUIREMENTS:
                1. Only extract contacts found in the provided content
                2. Require source_url for every contact
                3. Assign confidence scores (0.0-1.0) based on context
                4. Rank contacts by role likelihood (owner > GM > info@)
                5. Include evidence quotes showing where contact was found

                Return JSON matching this schema:
                {{
                    "contacts": [
                        {{
                            "name": "Full Name",
                            "title": "Job Title",
                            "email": "email@domain.com",
                            "phone": "(123) 456-7890",
                            "source_url": "https://source.com",
                            "confidence": 0.85,
                            "evidence": [{{"quote": "Found this contact in...", "source_url": "https://source.com"}}]
                        }}
                    ],
                    "owner_guess": {{
                        "name": "Best Guess Owner",
                        "confidence": 0.75,
                        "evidence": [{{"quote": "...", "source_url": "..."}}]
                    }}
                }}
                """,
                agent=enrichment_agent,
                expected_output="Valid JSON contact extraction"
            )

            # Execute contact extraction
            extraction_crew = Crew(agents=[enrichment_agent], tasks=[extraction_task], verbose=settings.crew_verbose)
            extraction_result = extraction_crew.kickoff()
            extraction_text = str(extraction_result)

            # Parse extraction results
            enriched_contacts = []
            owner_guess = None

            try:
                json_start = extraction_text.find('{')
                json_end = extraction_text.rfind('}') + 1
                if json_start >= 0:
                    extraction_json = json.loads(extraction_text[json_start:json_end])

                    # Validate and create ContactResult objects
                    for contact_data in extraction_json.get('contacts', []):
                        try:
                            if contact_data.get('confidence', 0) >= 0.7:  # Only high-confidence contacts
                                contact_result = ContactResult(**contact_data)
                                enriched_contacts.append(contact_result.dict())
                        except Exception as e:
                            log.debug(f"Invalid contact data: {e}")
                            continue

                    # Handle owner guess
                    if 'owner_guess' in extraction_json:
                        owner_guess = extraction_json['owner_guess']

            except Exception as e:
                log.warning(f"Failed to parse contact extraction: {e}")

            # Add AI insights to candidate
            enhanced_candidate = candidate.copy()
            enhanced_candidate['ai_contacts'] = enriched_contacts
            enhanced_candidate['ai_owner_guess'] = owner_guess
            enhanced_candidate['ai_contact_search_targets'] = search_targets
            enhanced_candidate['ai_enriched'] = True

            enriched_candidates.append(enhanced_candidate)

        log.info(f"✅ AI enrichment complete for {len(enriched_candidates)} candidates")
        return enriched_candidates

    except Exception as e:
        log.warning(f"AI enrichment failed: {e}")
        return candidates
