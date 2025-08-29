import typer
from tenacity import retry, wait_exponential, stop_after_attempt
from dotenv import load_dotenv
from src.utils.logging import get_logger
from src.utils.dates import to_iso, within_30_60
from src.utils.contacts import extract_emails, extract_phones, extract_restaurant_domain, scrape_official_site
from src.utils.io import to_csv
from src.queries import harris_queries
from src import firecrawl_client as fc
from src.sweepers.tabc import fetch_tabc_pending_original
from src.sweepers.houston_permits import fetch_sold_permits_restaurant_like
from src.agents import run_crew_pipeline, ai_validate_candidates, ai_enrich_contacts
from src.utils.matching import match_restaurants_with_government_data, get_matching_summary

# Load environment variables from .env file
load_dotenv()

app = typer.Typer(help="Harris County restaurant openings pipeline")
log = get_logger("pipeline", log_to_file=True, json_logs=True)

state = {
    "discovered": [],   # raw search results
    "candidates": [],   # filtered by date
    "contacts": [],     # enriched contacts
    "tabc": [],         # tabc rows
    "permits": [],      # permit rows
    "crew_results": []  # crew ai results
}

def reset_state():
    """Reset global state to prevent bleed-through between pipeline runs"""
    global state
    state = {
        "discovered": [],
        "candidates": [],
        "contacts": [],
        "tabc": [],
        "permits": [],
        "crew_results": []
    }
    log.info("🔄 State reset - ready for fresh pipeline run")
    log.log_pipeline_event("pipeline_started", {"pipeline_type": "state_reset"})

@retry(
    wait=wait_exponential(multiplier=2, min=10, max=120),  # More conservative retry
    stop=stop_after_attempt(3),
    reraise=True
)
def _search(query: str, delay: float = 3.0):  # Increased default delay
    """Search with rate limiting and retry logic for open source scraper"""
    import time
    time.sleep(delay)  # Rate limiting delay
    try:
        result = fc.search(query, limit=25, tbs="qdr:w")
        return result
    except Exception as e:
        log.warning(f"Search failed for query '{query[:50]}...': {e}")
        raise

@retry(
    wait=wait_exponential(multiplier=1, min=4, max=30),
    stop=stop_after_attempt(3),
    reraise=False
)
def _scrape_with_retry(url: str):
    """Scrape URL with retry logic and fallback"""
    try:
        result = fc.scrape(url)
        return result
    except Exception as e:
        log.warning(f"Scrape failed for {url}: {e}")
        return {"markdown": "", "emails": [], "phones": [], "url": url}

@retry(
    wait=wait_exponential(multiplier=2, min=8, max=120),
    stop=stop_after_attempt(3),
    reraise=False
)
def _extract_with_retry(urls: list):
    """Extract data from URLs with retry logic and fallback"""
    try:
        result = fc.extract(urls)
        return result
    except Exception as e:
        log.warning(f"Extract failed for {len(urls)} URLs: {e}")
        return {"data": []}

@app.command("run")
def run_all():
    """Run complete pipeline (Direct API approach)"""
    reset_state()
    discover()
    contacts()
    enrich()
    export_csv()

@app.command("crew-run")
def crew_run_all():
    """Run complete pipeline using CrewAI agents"""
    reset_state()
    try:
        crew_result = run_crew_pipeline()
        state["crew_results"] = [crew_result]
        log.info("CrewAI pipeline completed successfully")
        crew_export_csv()
    except Exception as e:
        log.error(f"CrewAI pipeline failed: {e}")
        raise

@app.command("run-both")
def run_both():
    """Run both Direct API and CrewAI pipelines"""
    reset_state()
    log.info("Starting both pipeline approaches...")

    # Run direct API approach
    discover()
    contacts()
    enrich()

    # Run CrewAI approach
    try:
        crew_result = run_crew_pipeline()
        state["crew_results"] = [crew_result]
        log.info("Both pipelines completed successfully")
    except Exception as e:
        log.error(f"CrewAI pipeline failed, but direct API results are available: {e}")

    export_both_csv()

@app.command("hybrid-run")
def hybrid_pipeline():
    """Hybrid pipeline: Direct API discovery + AI validation/enrichment"""
    reset_state()
    log.info("🚀 Starting Hybrid Pipeline: Direct API + AI Validation")

    # Phase 1: Fast Direct API discovery
    log.info("📊 Phase 1: Direct API Discovery")
    discover()
    contacts()

    # Phase 2: AI validation and quality scoring
    log.info("🤖 Phase 2: AI Validation & Quality Scoring")
    candidates = state.get("contacts", [])
    if candidates:
        # Import the new AI functions and scoring
        from src.agents import ai_validate_candidates, compute_priority
        from src.models import ValidationResult

        validation_results = ai_validate_candidates(candidates)

        # Add structured validation results and composite scores to candidates
        validated_count = 0
        for candidate in candidates:
            from src.agents import candidate_key
            key = candidate_key(candidate)
            validation_result = validation_results.get(key)

            if validation_result:
                # Add validation result data
                candidate['validation_result'] = validation_result.dict()
                candidate['canonical_name'] = validation_result.canonical_name
                candidate['window_label'] = validation_result.window_label
                candidate['normalized_date'] = validation_result.normalized_date
                candidate['p_open_30_60'] = validation_result.p_open_30_60
                candidate['validation_signals'] = validation_result.signals
                candidate['validation_evidence'] = [e.dict() for e in validation_result.evidence]
                candidate['validation_reasons'] = validation_result.reasons

                # Calculate composite priority score (will be updated with government data later)
                candidate['priority_score'] = compute_priority(validation_result, 0.0)
                candidate['quality_level'] = 'High' if candidate['priority_score'] >= 0.8 else 'Medium' if candidate['priority_score'] >= 0.6 else 'Low'

                # For backward compatibility
                candidate['quality_score'] = candidate['priority_score']

                validated_count += 1

        log.info(f"✅ AI validation completed for {validated_count}/{len(candidates)} candidates")

    # Phase 3: AI enrichment for high-quality leads
    log.info("🔍 Phase 3: AI Contact Enrichment")
    high_quality_candidates = [c for c in candidates if c.get('priority_score', 0) >= 0.7]
    if high_quality_candidates:
        from src.agents import ai_enrich_contacts
        enriched_candidates = ai_enrich_contacts(high_quality_candidates)

        # Update state with enriched data using candidate_key for matching
        for enriched in enriched_candidates:
            from src.agents import candidate_key
            enriched_key = candidate_key(enriched)
            for i, candidate in enumerate(candidates):
                candidate_key_val = candidate_key(candidate)
                if candidate_key_val == enriched_key:
                    # Merge enrichment data
                    candidate.update(enriched)
                    break

        log.info(f"✅ AI enrichment completed for {len(enriched_candidates)} high-quality leads")

    # Phase 4: Government Data Enrichment & Cross-Referencing
    log.info("📋 Phase 4: Government Data Enrichment & Cross-Referencing")

    # Fetch government data
    tabc_licenses = fetch_tabc_pending_original()
    houston_permits = fetch_sold_permits_restaurant_like()

    log.info(f"📊 Government Data: {len(tabc_licenses)} TABC licenses, {len(houston_permits)} Houston permits")

    # Cross-reference restaurant leads with government data
    if candidates:
        enriched_candidates = match_restaurants_with_government_data(candidates, tabc_licenses, houston_permits)

        # Update state with enriched data using candidate_key matching
        for enriched in enriched_candidates:
            from src.agents import candidate_key
            enriched_key = candidate_key(enriched)
            for i, candidate in enumerate(candidates):
                candidate_key_val = candidate_key(candidate)
                if candidate_key_val == enriched_key:
                    candidate.update(enriched)
                    break

        # Update composite scores with government data
        for candidate in candidates:
            if 'validation_result' in candidate:
                from src.models import ValidationResult
                from src.agents import compute_priority

                validation_result = ValidationResult(**candidate['validation_result'])
                government_score = candidate.get('government_data_score', 0.0)
                candidate['priority_score'] = compute_priority(validation_result, government_score)
                candidate['quality_level'] = 'High' if candidate['priority_score'] >= 0.8 else 'Medium' if candidate['priority_score'] >= 0.6 else 'Low'
                candidate['quality_score'] = candidate['priority_score']  # For backward compatibility

        # Generate matching summary
        matching_summary = get_matching_summary(enriched_candidates)
        log.info("📈 Government Data Matching Summary:")
        log.info(f"   • Restaurants with TABC matches: {matching_summary['restaurants_with_tabc']}")
        log.info(f"   • Restaurants with permit matches: {matching_summary['restaurants_with_permits']}")
        log.info(f"   • Restaurants with both sources: {matching_summary['restaurants_with_both']}")
        log.info(f"   • Average government data score: {matching_summary['average_government_score']}")
        log.info(f"   • Coverage: {matching_summary['coverage_percentage']}%")

    # Phase 5: Smart export
    log.info("💾 Phase 5: Smart Export with Quality Scores")
    export_hybrid_csv()

    log.info("🎉 Hybrid pipeline completed successfully!")

@app.command()
def discover():
    """Lead Finder + Date Qualifier (Direct API) with open source scraper rate limiting"""
    queries = harris_queries()
    results = []
    batch_size = 1  # Single query at a time to avoid rate limits
    delay_between_batches = 5.0  # Longer delay between queries

    log.info(f"🔍 Starting discovery with {len(queries)} queries in batches of {batch_size}")

    for i in range(0, len(queries), batch_size):
        batch_queries = queries[i:i + batch_size]
        log.info(f"📦 Processing batch {i//batch_size + 1}/{len(queries)//batch_size + 1} with {len(batch_queries)} queries")

        for j, q in enumerate(batch_queries):
            try:
                # Add delay for each query in batch (except first one)
                delay = delay_between_batches if j > 0 else 0.5
                log.info(f"  🔎 Searching: {q[:60]}...")
                res = _search(q, delay=delay)

                for item in res.web:
                    # Handle different result object types safely
                    url = getattr(item, 'url', getattr(item, 'link', ''))
                    title = getattr(item, 'title', getattr(item, 'name', 'No title'))
                    content = getattr(item, 'markdown', getattr(item, 'description', getattr(item, 'snippet', '')))

                    if url:  # Only add if we have a URL
                        results.append({"query": q, "url": url, "title": title, "content": content})

                log.info(f"  ✅ Found {len(res.web)} results")
            except Exception as e:
                log.warning(f"  ❌ Search failed for {q}: {e}")

        # Add delay between batches (except for last batch)
        if i + batch_size < len(queries):
            log.info(f"⏳ Waiting {delay_between_batches}s before next batch...")
            import time
            time.sleep(delay_between_batches)

    state["discovered"] = results
    log.info(f"🎯 Discovery complete! Found {len(results)} total results")
    log.log_pipeline_event("discovery_completed", {
        "total_results": len(results),
        "candidates_found": len(state.get("candidates", []))
    })
    # Extract & filter dates
    urls = [r["url"] for r in results]
    if not urls:
        log.info("No URLs discovered.")
        return
    job = _extract_with_retry(urls)
    # Handle different response shapes from extract with better validation
    if hasattr(job, "data"):
        data = job.data
    elif isinstance(job, dict):
        data = job.get("data", [])
    else:
        data = getattr(job, "__dict__", {}).get("data", [])

    # Ensure we have a list of items
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict) and "data" in data:
        items = data["data"]
    else:
        items = []

    log.info(f"📊 Extracted data from {len(items)} URLs")
    candidates = []
    for it in items:
        name = it.get("restaurant_name")
        od = to_iso(it.get("opening_date") or "")
        if name and od and within_30_60(od):
            candidates.append({
                "restaurant_name": name,
                "opening_date": od,
                "city": it.get("city"),
                "source_url": it.get("url") or ""  # if present
            })
    state["candidates"] = candidates
    log.info(f"Candidates in +30–60d: {len(candidates)}")

@app.command()
def contacts():
    """Owner Hunter via map+scrape on each candidate's domain with official site detection."""
    contacts_out = []
    batch_size = 3  # Smaller batch size for official site scraping
    delay_between_requests = 2.0  # Longer delay for official site scraping

    candidates = state["candidates"]
    log.info(f"📞 Starting enhanced contact extraction for {len(candidates)} candidates in batches of {batch_size}")

    for i in range(0, len(candidates), batch_size):
        batch_candidates = candidates[i:i + batch_size]
        log.info(f"📦 Processing contact batch {i//batch_size + 1}/{(len(candidates)//batch_size) + 1}")

        for j, c in enumerate(batch_candidates):
            restaurant_name = c.get('restaurant_name', '')
            source_url = c.get("source_url") or ""

            if not restaurant_name:
                log.warning("  ⚠️ No restaurant name found, skipping")
                continue

            # Add delay between requests (except first one)
            if j > 0 or i > 0:
                import time
                time.sleep(delay_between_requests)

            contact_info = {**c, "owner_names": [], "emails": [], "phones": [], "contact_source": source_url}
            official_site_found = False

            try:
                # Step 1: Try to find official restaurant domain from article
                log.info(f"  🔍 Extracting domain for: {restaurant_name}")
                page = _scrape_with_retry(source_url)
                article_text = page.get("markdown") if isinstance(page, dict) else getattr(page, "markdown", "")

                official_domain = extract_restaurant_domain(article_text, restaurant_name)

                if official_domain and official_domain != source_url:
                    log.info(f"  🌐 Found official domain: {official_domain}")
                    try:
                        # Step 2: Scrape official restaurant site for better contact info
                        official_emails, official_phones = scrape_official_site(official_domain)
                        if official_emails or official_phones:
                            contact_info["emails"] = official_emails
                            contact_info["phones"] = official_phones
                            contact_info["contact_source"] = official_domain
                            official_site_found = True
                            log.info(f"  ✅ Official site: {len(official_emails)} emails, {len(official_phones)} phones")
                        else:
                            log.info("  ⚠️ Official site found but no contact info extracted")
                    except Exception as e:
                        log.warning(f"  ❌ Failed to scrape official site {official_domain}: {e}")

                # Step 3: Fallback to article scraping if no official site or no contacts found
                if not official_site_found:
                    log.info(f"  📄 Falling back to article scraping: {source_url[:60]}...")
                    if not article_text and source_url:
                        page = _scrape_with_retry(source_url)
                        article_text = page.get("markdown") if isinstance(page, dict) else getattr(page, "markdown", "")

                    emails = extract_emails(article_text)
                    phones = extract_phones(article_text)
                    contact_info["emails"] = emails
                    contact_info["phones"] = phones
                    contact_info["contact_source"] = source_url
                    log.info(f"  📝 Article: {len(emails)} emails, {len(phones)} phones")

                contacts_out.append(contact_info)

            except Exception as e:
                log.warning(f"  ❌ Contact extraction failed for {restaurant_name}: {e}")
                # Add with minimal info rather than skipping entirely
                contacts_out.append(contact_info)

    state["contacts"] = contacts_out
    log.info(f"🎯 Enhanced contact extraction complete! Processed {len(contacts_out)} candidates")

    # Summary statistics
    official_sites = sum(1 for c in contacts_out if c.get('contact_source') != c.get('source_url'))
    total_emails = sum(len(c.get('emails', [])) for c in contacts_out)
    total_phones = sum(len(c.get('phones', [])) for c in contacts_out)

    log.info(f"📊 Summary: {official_sites} official sites found, {total_emails} total emails, {total_phones} total phones")

    # Structured logging for analytics
    log.log_pipeline_event("contact_extraction_completed", {
        "candidates_processed": len(contacts_out),
        "official_sites_found": official_sites,
        "total_emails": total_emails,
        "total_phones": total_phones,
        "success_rate": len([c for c in contacts_out if c.get('emails') or c.get('phones')]) / len(contacts_out) if contacts_out else 0
    })

@app.command()
def enrich():
    """Run TABC and Permit sweepers; attach matches by address/city keywords when possible."""
    tabc = fetch_tabc_pending_original()
    permits = fetch_sold_permits_restaurant_like()
    state["tabc"] = tabc
    state["permits"] = permits
    log.info(f"TABC rows: {len(tabc)} | Permit rows: {len(permits)}")
    # TODO: implement fuzzy matching between contacts/candidates and tabc/permits by addr/name.

@app.command("export")
def export_csv(path: str = "output/harris_openings.csv"):
    rows = []
    for c in state["contacts"] or state["candidates"]:
        rows.append(c)
    to_csv(rows, path)
    log.info(f"Wrote {len(rows)} rows to {path}")

def _parse_crew_result(result):
    """Parse CrewAI result into structured restaurant data"""
    if not result:
        return None

    # Convert result to string if it's not already
    result_str = str(result)

    # Try to extract structured data from the result
    parsed_data = {
        "restaurant_name": None,
        "opening_date": None,
        "city": "Houston",  # Default to Houston area
        "emails": [],
        "phones": [],
        "source_url": None,
        "contact_info": result_str,
        "source": "CrewAI Pipeline"
    }

    # Look for restaurant names in the result
    import re

    # Restaurant name patterns
    name_patterns = [
        r'(?:restaurant|cafe|diner|bistro|grill|kitchen)\s*["""]?([^"""\n]+)["""]?',
        r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*(?:\s+Restaurant|\s+Cafe|\s+Diner|\s+Bistro)?)',
        r'(?:opening|opens|grand opening)\s+["""]?([^"""\n]+)["""]?'
    ]

    for pattern in name_patterns:
        match = re.search(pattern, result_str, re.IGNORECASE)
        if match:
            parsed_data["restaurant_name"] = match.group(1).strip()
            break

    # Date patterns
    date_patterns = [
        r'(\d{4}-\d{2}-\d{2})',  # ISO format
        r'(?:opening|opens|grand opening)\s+(?:on\s+)?([A-Za-z]+\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})',
        r'([A-Za-z]+\s+\d{4})',  # Month Year
        r'(?:in\s+)?([A-Za-z]+\s+\d{1,2}(?:st|nd|rd|th)?)'
    ]

    for pattern in date_patterns:
        match = re.search(pattern, result_str, re.IGNORECASE)
        if match:
            raw_date = match.group(1).strip()
            # Try to parse the date
            try:
                parsed_date = to_iso(raw_date)
                if parsed_date:
                    parsed_data["opening_date"] = parsed_date
                    break
            except:
                continue

    # Email extraction
    email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
    emails = re.findall(email_pattern, result_str, re.IGNORECASE)
    parsed_data["emails"] = list(set(emails))

    # Phone extraction
    phone_patterns = [
        r'\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}',
        r'\d{3}[-.\s]\d{3}[-.\s]\d{4}',
        r'\(\d{3}\)\s*\d{3}[-.\s]\d{4}'
    ]
    phones = []
    for pattern in phone_patterns:
        phones.extend(re.findall(pattern, result_str))
    parsed_data["phones"] = list(set(phones))

    # URL extraction
    url_pattern = r'https?://[^\s<>"{}|\\^`\[\]]+'
    urls = re.findall(url_pattern, result_str)
    if urls:
        # Filter out common unwanted URLs
        filtered_urls = [url for url in urls if not any(skip in url.lower() for skip in ['linkedin.com', 'facebook.com', 'twitter.com', 'instagram.com'])]
        if filtered_urls:
            parsed_data["source_url"] = filtered_urls[0]

    return parsed_data

@app.command("crew-export")
def crew_export_csv(path: str = "output/crew_harris_openings.csv"):
    """Export CrewAI results with parsed structured data"""
    rows = []
    for result in state["crew_results"]:
        # Try to parse the crew result into structured data
        parsed_data = _parse_crew_result(result)

        if parsed_data and parsed_data["restaurant_name"]:
            # Successfully parsed structured data
            row = {
                "restaurant_name": parsed_data["restaurant_name"],
                "opening_date": parsed_data["opening_date"] or "",
                "city": parsed_data["city"],
                "emails": ", ".join(parsed_data["emails"]),
                "phones": ", ".join(parsed_data["phones"]),
                "source_url": parsed_data["source_url"] or "",
                "contact_info": parsed_data["contact_info"],
                "source": parsed_data["source"]
            }
        else:
            # Fallback to raw result if parsing failed
            row = {
                "restaurant_name": "CrewAI Result (Unparsed)",
                "opening_date": "",
                "city": "Houston",
                "emails": "",
                "phones": "",
                "source_url": "",
                "contact_info": str(result),
                "source": "CrewAI Pipeline"
            }

        rows.append(row)

    to_csv(rows, path)
    log.info(f"Wrote {len(rows)} CrewAI rows to {path}")

    # Summary
    parsed_count = sum(1 for row in rows if "Unparsed" not in row["restaurant_name"])
    log.info(f"📊 Successfully parsed {parsed_count}/{len(rows)} CrewAI results")

@app.command("export-both")
def export_both_csv(direct_path: str = "output/direct_harris_openings.csv", crew_path: str = "output/crew_harris_openings.csv"):
    """Export results from both pipelines"""
    # Export direct API results
    direct_rows = []
    for c in state["contacts"] or state["candidates"]:
        direct_rows.append(c)
    to_csv(direct_rows, direct_path)
    
    # Export CrewAI results
    crew_rows = []
    for result in state["crew_results"]:
        # Try to parse the crew result into structured data
        parsed_data = _parse_crew_result(result)

        if parsed_data and parsed_data["restaurant_name"]:
            # Successfully parsed structured data
            crew_rows.append({
                "restaurant_name": parsed_data["restaurant_name"],
                "opening_date": parsed_data["opening_date"] or "",
                "city": parsed_data["city"],
                "emails": ", ".join(parsed_data["emails"]),
                "phones": ", ".join(parsed_data["phones"]),
                "source_url": parsed_data["source_url"] or "",
                "contact_info": parsed_data["contact_info"],
                "source": parsed_data["source"]
            })
        else:
            # Fallback to raw result if parsing failed
            crew_rows.append({
                "restaurant_name": "CrewAI Result (Unparsed)",
                "opening_date": "",
                "city": "Houston",
                "emails": "",
                "phones": "",
                "source_url": "",
                "contact_info": str(result),
                "source": "CrewAI Pipeline"
            })
    to_csv(crew_rows, crew_path)
    
    log.info(f"Wrote {len(direct_rows)} direct rows to {direct_path}")
    log.info(f"Wrote {len(crew_rows)} CrewAI rows to {crew_path}")

@app.command("hybrid-export")
def export_hybrid_csv(path: str = "output/hybrid_harris_openings.csv"):
    """Export hybrid pipeline results with AI quality scores"""
    rows = []

    # Get data from all pipeline stages
    contacts_data = state.get("contacts", [])
    tabc_data = state.get("tabc", [])
    permits_data = state.get("permits", [])

    for contact in contacts_data:
        # Get government data matches
        tabc_matches = contact.get("tabc_matches", [])
        permit_matches = contact.get("permit_matches", [])

        row = {
            # Basic restaurant info
            "restaurant_name": contact.get("restaurant_name", ""),
            "canonical_name": contact.get("canonical_name", ""),
            "opening_date": contact.get("opening_date", ""),
            "normalized_date": contact.get("normalized_date", ""),
            "city": contact.get("city", ""),

            # AI validation results
            "window_label": contact.get("window_label", ""),
            "p_open_30_60": contact.get("p_open_30_60", 0.0),
            "priority_score": contact.get("priority_score", 0.0),
            "quality_score": contact.get("quality_score", 0.0),  # Backward compatibility
            "quality_level": contact.get("quality_level", "Low"),
            "validation_reasons": contact.get("validation_reasons", ""),

            # Validation signals
            "signal_explicit_date": contact.get("validation_signals", {}).get("explicit_date", False),
            "signal_opening_soon": contact.get("validation_signals", {}).get("opening_soon", False),
            "signal_hiring": contact.get("validation_signals", {}).get("hiring", False),
            "signal_soft_open": contact.get("validation_signals", {}).get("soft_open", False),

            # Evidence (first 2 quotes)
            "evidence_1_quote": contact.get("validation_evidence", [{}])[0].get("quote", "") if len(contact.get("validation_evidence", [])) > 0 else "",
            "evidence_1_url": contact.get("validation_evidence", [{}])[0].get("source_url", "") if len(contact.get("validation_evidence", [])) > 0 else "",
            "evidence_2_quote": contact.get("validation_evidence", [{}])[1].get("quote", "") if len(contact.get("validation_evidence", [])) > 1 else "",
            "evidence_2_url": contact.get("validation_evidence", [{}])[1].get("source_url", "") if len(contact.get("validation_evidence", [])) > 1 else "",
            "evidence_count": len(contact.get("validation_evidence", [])),

            # Government data
            "government_data_score": contact.get("government_data_score", 0.0),
            "tabc_matches_count": len(tabc_matches),
            "permit_matches_count": len(permit_matches),
            "has_tabc_license": len(tabc_matches) > 0,
            "has_building_permit": len(permit_matches) > 0,

            # Best TABC match details
            "top_tabc_match": tabc_matches[0]['license'].get('trade_name', '') if tabc_matches else '',
            "top_tabc_confidence": tabc_matches[0]['confidence'] if tabc_matches else 0,
            "tabc_license_type": tabc_matches[0]['license'].get('license_type', '') if tabc_matches else '',

            # Best permit match details
            "top_permit_match": permit_matches[0]['permit'].get('desc', '') if permit_matches else '',
            "top_permit_confidence": permit_matches[0]['confidence'] if permit_matches else 0,
            "permit_project_cost": permit_matches[0]['permit'].get('est_cost', '') if permit_matches else '',

            # Contact information
            "emails": ", ".join(contact.get("emails", [])),
            "phones": ", ".join(contact.get("phones", [])),
            "source_url": contact.get("source_url", ""),
            "address_guess": contact.get("address_guess", ""),
            "domain_guess": contact.get("domain_guess", ""),

            # AI enrichment
            "ai_enriched": contact.get("ai_enriched", False),
            "ai_contacts": contact.get("ai_contacts", []),
            "ai_owner_guess": contact.get("ai_owner_guess", {}),
            "contact_search_targets": contact.get("ai_contact_search_targets", []),

            # Legacy fields for backward compatibility
            "ai_insights": contact.get("ai_enrichment", ""),
            "contact_source": contact.get("contact_source", ""),
        }
        rows.append(row)

    # Sort by priority score (highest first)
    rows.sort(key=lambda x: x.get("priority_score", 0), reverse=True)

    to_csv(rows, path)
    log.info(f"Wrote {len(rows)} hybrid rows to {path} (sorted by priority score)")

    # Summary statistics
    high_quality = len([r for r in rows if r.get("quality_score", 0) >= 0.8])
    ai_enriched = len([r for r in rows if r.get("ai_enriched", False)])

    log.info(f"📊 Summary: {high_quality} high-quality leads, {ai_enriched} AI-enriched, {len(rows)} total")

@app.command("cache-status")
def cache_status():
    """Show cache status and statistics."""
    from src.utils.cache import get_cache
    cache = get_cache()
    stats = cache.get_cache_stats()

    print("📦 Government Data Cache Status")
    print("=" * 40)
    print(f"Cache Directory: {stats.get('cache_dir', 'N/A')}")
    print(f"TTL Hours: {stats.get('ttl_hours', 'N/A')}")
    print(f"Total Files: {stats.get('total_files', 0)}")
    print(f"Valid Files: {stats.get('valid_files', 0)}")
    print(f"Expired Files: {stats.get('expired_files', 0)}")
    print(f"Total Size: {stats.get('total_size_mb', 0):.2f} MB")

    if stats.get('error'):
        print(f"❌ Error: {stats['error']}")

@app.command("cache-clear")
def cache_clear():
    """Clear expired cache files."""
    from src.utils.cache import get_cache
    cache = get_cache()
    removed = cache.clear_expired()
    print(f"🧹 Cleared {removed} expired cache files")

@app.command("monitoring-status")
def monitoring_status():
    """Show monitoring system status."""
    from src.utils.monitoring import get_monitoring_status, generate_health_report

    status = get_monitoring_status()
    print("📊 Government Data Monitoring Status")
    print("=" * 40)
    print(f"Active Scrapers: {status.get('active_scrapers', 0)}")
    print(f"Alerts Today: {status.get('total_alerts_today', 0)}")
    print(f"Alert Rules Active: {status.get('alert_rules_active', 0)}")
    print(f"Email Alerts: {'✅ Enabled' if status.get('email_alerts_enabled') else '❌ Disabled'}")
    print(f"Slack Alerts: {'✅ Enabled' if status.get('slack_alerts_enabled') else '❌ Disabled'}")

    if status.get('recent_alerts'):
        print("\n🚨 Recent Alerts:")
        for alert in status.get('recent_alerts', []):
            print(f"  • {alert.get('timestamp', '')}: {alert.get('rule_name', '')} ({alert.get('severity', '')})")

@app.command("health-report")
def health_report():
    """Generate and display health report."""
    from src.utils.monitoring import generate_health_report
    report = generate_health_report()
    print(report)

@app.command("rate-limiter-status")
def rate_limiter_status():
    """Show rate limiter status."""
    from src.utils.rate_limiter import get_rate_limiter
    limiter = get_rate_limiter()
    status = limiter.get_status()

    print("⏱️ Rate Limiter Status")
    print("=" * 40)
    print(f"Backoff Active: {'✅ Yes' if status.get('backoff_active') else '❌ No'}")
    if status.get('backoff_until'):
        print(f"Backoff Until: {status['backoff_until']}")
    print(f"Consecutive Failures: {status.get('consecutive_failures', 0)}")
    print(f"Domains Tracked: {status.get('domains_tracked', 0)}")
    print(f"Total Requests: {status.get('total_requests_tracked', 0)}")

@app.command("system-status")
def system_status():
    """Show complete system status."""
    print("🏥 Government Data Integration System Status")
    print("=" * 50)

    # Cache status
    cache_status()

    print()

    # Rate limiter status
    rate_limiter_status()

    print()

    # Monitoring status
    monitoring_status()

    print("\n✅ System check complete!")


if __name__ == "__main__":
    app()
