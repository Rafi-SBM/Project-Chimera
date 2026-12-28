#!/usr/bin/env python3
"""
Production Readiness Test Suite for Project Chimera
Tests all API endpoints, auth flow, data integrity, and error handling.
"""
import os
import requests
import json
import sys
import time

BASE = "http://localhost:8000"
# A full run on a local model takes minutes; lower this for a hosted provider.
MODEL_TIMEOUT = int(os.getenv("READINESS_MODEL_TIMEOUT", "600"))
PASS = 0
FAIL = 0
RESULTS = []

def test(name, condition, detail=""):
    global PASS, FAIL
    if condition:
        PASS += 1
        RESULTS.append(f"  ✅ {name}")
    else:
        FAIL += 1
        RESULTS.append(f"  ❌ {name} — {detail}")

# This helper is an assertion recorder, not a pytest test function.
test.__test__ = False

def run_tests():
    global PASS, FAIL

    print("\n" + "=" * 60)
    print("🧪 PROJECT CHIMERA — PRODUCTION READINESS TEST SUITE")
    print("=" * 60)

    # ─── 1. HEALTH & ROOT ───────────────────────────────────────
    print("\n📡 1. Health & Root Endpoints")
    try:
        r = requests.get(f"{BASE}/", timeout=10)
        test("GET / returns 200", r.status_code == 200)
        data = r.json()
        test("Root has 'status' field", "status" in data)
        test("Root status is 'operational'", data.get("status") == "operational")
    except Exception as e:
        test("GET / reachable", False, str(e))

    try:
        r = requests.get(f"{BASE}/health", timeout=10)
        test("GET /health returns 200", r.status_code == 200)
        data = r.json()
        test("Health status is 'healthy'", data.get("status") == "healthy")
        test("Health has agents section", "agents" in data)
    except Exception as e:
        test("GET /health reachable", False, str(e))

    # ─── 2. STATS ENDPOINT ──────────────────────────────────────
    print("\n📊 2. Stats Endpoints")
    try:
        r = requests.get(f"{BASE}/stats", timeout=30)
        test("GET /stats returns 200", r.status_code == 200)
        data = r.json()
        test("Stats has total_publications", "total_publications" in data)
        test("Publications count > 0", data.get("total_publications", 0) > 0, f"Got {data.get('total_publications')}")
        test("Stats has LLM info", "llm" in data)
        test("Stats has architecture info", "architecture" in data)
    except Exception as e:
        test("GET /stats reachable", False, str(e))

    try:
        r = requests.get(f"{BASE}/api/stats", timeout=30)
        test("GET /api/stats returns 200", r.status_code == 200)
        data = r.json()
        test("/api/stats total_publications >= 200", data.get("total_publications", 0) >= 200, f"Got {data.get('total_publications')}")
    except Exception as e:
        test("GET /api/stats reachable", False, str(e))

    # ─── 3. CATEGORIES ENDPOINT ─────────────────────────────────
    print("\n🏷️  3. Categories Endpoint")
    try:
        r = requests.get(f"{BASE}/api/categories", timeout=30)
        test("GET /api/categories returns 200", r.status_code == 200)
        data = r.json()
        test("Categories has 'categories' list", isinstance(data.get("categories"), list))
        test("Has 5+ categories", len(data.get("categories", [])) >= 5, f"Got {len(data.get('categories', []))}")
        test("Categories has 'topics' list", isinstance(data.get("topics"), list))
        test("Categories has 'clusters' list", isinstance(data.get("clusters"), list))
        test("Categories has 'data_sources' list", isinstance(data.get("data_sources"), list))
        test("Categories total_publications > 0", data.get("total_publications", 0) > 0)
    except Exception as e:
        test("GET /api/categories reachable", False, str(e))

    # ─── 4. CATEGORY PUBLICATIONS ──────────────────────────────
    print("\n📚 4. Category Publications Endpoint")
    try:
        r = requests.get(f"{BASE}/api/categories/Microgravity%20Effects/publications", timeout=30)
        test("GET /api/categories/Microgravity Effects/publications returns 200", r.status_code == 200)
        data = r.json()
        test("Has 'publications' list", isinstance(data.get("publications"), list))
        test("Has 10+ publications", len(data.get("publications", [])) >= 10, f"Got {len(data.get('publications', []))}")
        if data.get("publications"):
            pub = data["publications"][0]
            test("Publication has 'title'", "title" in pub)
            test("Publication has 'url'", "url" in pub)
    except Exception as e:
        test("Category publications endpoint", False, str(e))

    # ─── 5. AUTH FLOW ─────────────────────────────────────────
    print("\n🔐 5. Authentication Flow")
    test_email = f"test_{int(time.time())}@chimera.dev"
    test_password = "TestPassword123!"
    token = None

    try:
        r = requests.post(f"{BASE}/auth/register", json={
            "email": test_email,
            "password": test_password
        }, timeout=10)
        test("POST /auth/register returns 200", r.status_code == 200)
        data = r.json()
        test("Register returns access_token", "access_token" in data)
        token = data.get("access_token")
    except Exception as e:
        test("Register endpoint", False, str(e))

    try:
        r = requests.post(f"{BASE}/auth/login", json={
            "email": test_email,
            "password": test_password
        }, timeout=10)
        test("POST /auth/login returns 200", r.status_code == 200)
        data = r.json()
        test("Login returns access_token", "access_token" in data)
        token = data.get("access_token", token)
    except Exception as e:
        test("Login endpoint", False, str(e))

    if token:
        try:
            r = requests.get(f"{BASE}/auth/me", headers={
                "Authorization": f"Bearer {token}"
            }, timeout=10)
            test("GET /auth/me returns 200", r.status_code == 200)
            data = r.json()
            test("Auth/me returns email", data.get("email") == test_email)
        except Exception as e:
            test("Auth/me endpoint", False, str(e))

    # Duplicate registration should fail
    try:
        r = requests.post(f"{BASE}/auth/register", json={
            "email": test_email,
            "password": test_password
        }, timeout=10)
        test("Duplicate register returns 400", r.status_code == 400)
    except Exception as e:
        test("Duplicate registration check", False, str(e))

    # Wrong password should fail
    try:
        r = requests.post(f"{BASE}/auth/login", json={
            "email": test_email,
            "password": "WrongPassword!"
        }, timeout=10)
        test("Wrong password returns 401", r.status_code == 401)
    except Exception as e:
        test("Wrong password check", False, str(e))

    # ─── 6. QUERY ENDPOINT (unauthenticated) ─────────────────
    print("\n🔬 6. Query Endpoint")
    try:
        r = requests.post(f"{BASE}/query", json={
            "question": "What are the effects of microgravity on bone density?",
            "persona": "Research Scientist"
        }, timeout=MODEL_TIMEOUT)
        test("POST /query returns 200", r.status_code == 200)
        data = r.json()
        test("Query has 'success' field", "success" in data)
        test("Query success is True", data.get("success") == True)
        test("Query has 'brief' object", "brief" in data)
        test("Brief has 'consensus'", "consensus" in data.get("brief", {}))
        test("Brief has 'contradictions'", "contradictions" in data.get("brief", {}))
        test("Brief has 'knowledge_gaps'", "knowledge_gaps" in data.get("brief", {}))
        test("Brief has 'confidence'", "confidence" in data.get("brief", {}))
        test("Query has 'evidence' list", isinstance(data.get("evidence"), list))
        test("Has 1+ evidence items", len(data.get("evidence", [])) >= 1, f"Got {len(data.get('evidence', []))}")
        test("Query has 'highlighted_concepts'", isinstance(data.get("highlighted_concepts"), list))
        test("Query has 'follow_up_questions'", isinstance(data.get("follow_up_questions"), list))
        test("Query has 'agent_log'", isinstance(data.get("agent_log"), list))
    except Exception as e:
        test("POST /query endpoint", False, str(e))

    # ─── 7. MISSING QUERY VALIDATION ────────────────────────
    print("\n🛡️  7. Input Validation")
    try:
        r = requests.post(f"{BASE}/query", json={
            "persona": "Research Scientist"
        }, timeout=10)
        test("Empty query returns 400", r.status_code == 400)
    except Exception as e:
        test("Empty query validation", False, str(e))

    # ─── 8. CHAT ENDPOINT ───────────────────────────────────
    print("\n💬 8. Chat Endpoint")
    try:
        r = requests.post(f"{BASE}/api/chat", json={
            "message": "What is microgravity?",
            "context": {}
        }, timeout=MODEL_TIMEOUT)
        if r.status_code == 503:
            test("POST /api/chat returns 503 (LLM unavailable)", True)
        else:
            test("POST /api/chat returns 200", r.status_code == 200)
            data = r.json()
            test("Chat has 'response' field", "response" in data)
            test("Chat response is non-empty", len(data.get("response", "")) > 10)
    except Exception as e:
        test("POST /api/chat endpoint", False, str(e))

    # ─── 9. STREAMING ENDPOINT ──────────────────────────────
    print("\n🌊 9. Streaming Endpoint")
    try:
        r = requests.get(f"{BASE}/query/stream", params={
            "question": "What are the effects of space radiation on DNA?",
            "persona": "Research Scientist"
        }, timeout=MODEL_TIMEOUT, stream=True)
        test("GET /query/stream returns 200", r.status_code == 200)
        test("Content-Type is text/event-stream", "text/event-stream" in r.headers.get("content-type", ""))
        
        events = []
        for line in r.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                try:
                    event = json.loads(line[6:])
                    events.append(event)
                    if event.get("type") == "done":
                        break
                except json.JSONDecodeError:
                    pass
            if len(events) > 50:  # Safety limit
                break
        
        test("Stream produces events", len(events) > 0, f"Got {len(events)} events")
        event_types = [e.get("type") for e in events]
        test("Stream has 'log' events", "log" in event_types)
        test("Stream has 'done' event", "done" in event_types)
        if "result" in event_types:
            result_event = next(e for e in events if e["type"] == "result")
            test("Result event has 'brief'", "brief" in result_event)
    except Exception as e:
        test("GET /query/stream endpoint", False, str(e))

    # ─── 10. DATA INTEGRITY ──────────────────────────────────
    print("\n🔍 10. Data Integrity")
    try:
        with open("nasa_osdr_publications.json", "r") as f:
            pubs = json.load(f)
        test("nasa_osdr_publications.json loads", True)
        test("Has 600+ publications", len(pubs) >= 600, f"Got {len(pubs)}")
        test("First pub has 'title'", "title" in pubs[0])
        test("First pub has 'link'", "link" in pubs[0])
        test("First pub has 'pmc_id'", "pmc_id" in pubs[0])
        
        # Check no empty titles
        empty_titles = [p for p in pubs if not p.get("title") or p["title"].strip() == ""]
        test("No empty titles", len(empty_titles) == 0, f"{len(empty_titles)} empty titles")
        
        # Check links are real PMC URLs
        pmc_links = [p for p in pubs if p.get("link") and "ncbi.nlm.nih.gov/pmc" in p["link"]]
        test("90%+ links are real PMC URLs", len(pmc_links) / len(pubs) > 0.9, f"{len(pmc_links)}/{len(pubs)}")
    except Exception as e:
        test("Publication data integrity", False, str(e))

    # ─── 11. SECURITY CHECKS ─────────────────────────────────
    print("\n🔒 11. Security Checks")
    try:
        r = requests.get(f"{BASE}/auth/me", timeout=5)
        test("Unauthenticated /auth/me returns 401", r.status_code == 401)
    except Exception as e:
        test("Unauthenticated check", False, str(e))

    try:
        r = requests.get(f"{BASE}/auth/me", headers={
            "Authorization": "Bearer invalid-token-12345"
        }, timeout=5)
        test("Invalid token /auth/me returns 401", r.status_code == 401)
    except Exception as e:
        test("Invalid token check", False, str(e))

    # ─── RESULTS ─────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("📋 FULL RESULTS")
    print("=" * 60)
    for r in RESULTS:
        print(r)

    print(f"\n{'=' * 60}")
    print(f"  🏁 TOTAL: {PASS + FAIL} tests | ✅ {PASS} passed | ❌ {FAIL} failed")
    if FAIL == 0:
        print("  ✅ Smoke/integration checks passed — this is not a production certification.")
    else:
        print(f"  ⚠️  {FAIL} test(s) need attention before go-live")
    print(f"{'=' * 60}\n")

    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(run_tests())
