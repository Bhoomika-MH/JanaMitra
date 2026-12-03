"""AI Authority Copilot: RAG over knowledge_base + safe predefined parameterized tools,
jurisdiction-aware retrieval, conversational memory, structured charts, and follow-ups.
No unrestricted LLM-generated SQL and no unauthorized state mutations.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from ..database import db
from ..security import check_jurisdiction_access
from .ai_engine import cosine_similarity, embed_text


def _parse_dt(val: str | None) -> datetime:
    if not val:
        return datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(val).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _scope_complaints(user: dict[str, Any]) -> list[dict[str, Any]]:
    rows = db.query_all(
        """SELECT c.*, d.name AS department_name, d.code AS department_code, d.sla_hours
           FROM complaints c
           LEFT JOIN departments d ON d.id = c.department_id
           ORDER BY c.priority_score DESC, c.created_at DESC"""
    )
    return [r for r in rows if check_jurisdiction_access(user, r.get("ward"), r.get("department_id"))]


def _scope_incidents(user: dict[str, Any]) -> list[dict[str, Any]]:
    rows = db.query_all(
        """SELECT i.*, d.name AS department_name, d.code AS department_code, d.sla_hours
           FROM incidents i
           LEFT JOIN departments d ON d.id = i.department_id
           ORDER BY i.priority_score DESC, i.latest_report DESC"""
    )
    return [r for r in rows if check_jurisdiction_access(user, r.get("ward"), r.get("department_id"))]


def _rag_retrieve_policies(query: str, top_k: int = 3) -> list[dict[str, Any]]:
    docs = db.query_all("SELECT * FROM knowledge_base ORDER BY id")
    q_vec = embed_text(query)
    q_words = {w for w in re.findall(r"[a-z0-9]{3,}", query.lower())}

    scored = []
    for d in docs:
        doc_text = f"{d.get('title', '')} {d.get('content', '')} {d.get('tags', '')}"
        emb = d.get("embedding")
        if isinstance(emb, str):
            try:
                emb_vec = json.loads(emb)
            except Exception:
                emb_vec = []
        else:
            emb_vec = emb or []
        if not emb_vec:
            emb_vec = embed_text(doc_text)
        sem = cosine_similarity(q_vec, emb_vec)
        kw_hits = sum(1 for w in q_words if w in doc_text.lower())
        hybrid = 0.6 * sem + 0.4 * min(1.0, kw_hits / max(1, len(q_words)))
        scored.append((hybrid, d))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "id": d["id"],
            "title": d["title"],
            "category": d["category"],
            "source": d["source"],
            "content": d["content"],
            "relevance": round(sc, 3),
        }
        for sc, d in scored[:top_k]
        if sc > 0.12
    ]


def answer_copilot_query(
    *,
    user: dict[str, Any],
    question: str,
    conversation_id: int | None = None,
) -> dict[str, Any]:
    """Execute safe predefined tools + RAG retrieval and persist conversational memory."""
    q = question.strip()
    ql = q.lower()

    # Load or create conversation belonging to this user
    if conversation_id:
        conv = db.query_one(
            "SELECT * FROM copilot_conversations WHERE id = ? AND user_id = ?",
            (conversation_id, user["id"]),
        )
        if not conv:
            conversation_id = None
    if not conversation_id:
        conversation_id = db.insert(
            "INSERT INTO copilot_conversations (user_id, title) VALUES (?, ?)",
            (user["id"], q[:60] or "Copilot Session"),
        )

    # Fetch last 6 messages for conversational memory context
    history = db.query_all(
        "SELECT role, content FROM copilot_messages WHERE conversation_id = ? ORDER BY id DESC LIMIT 6",
        (conversation_id,),
    )
    history.reverse()

    complaints = _scope_complaints(user)
    incidents = _scope_incidents(user)
    depts = db.query_all("SELECT * FROM departments ORDER BY id")
    now = datetime.now(timezone.utc)

    tools_used: list[str] = []
    sources: list[dict[str, Any]] = []
    structured_data: dict[str, Any] = {}
    follow_ups: list[str] = []
    answer_lines: list[str] = []

    jurisdiction_label = user.get("ward") or "All Wards"

    # Follow-up resolution using memory if query is short ("tell me more", "what about policy", etc.)
    last_topic = " ".join(m["content"].lower() for m in history[-2:]) if history else ""
    effective_q = ql if len(ql.split()) > 3 else f"{ql} {last_topic}".strip()

    if any(k in ql for k in ("critical", "urgent", "high priority", "emergency")):
        tools_used.extend(["tool_critical_incidents(jurisdiction_scoped)", "tool_rag_policy_search"])
        crit_inc = [i for i in incidents if i.get("priority_level") == "Critical" and i.get("status") != "Resolved"]
        crit_comp = [c for c in complaints if c.get("priority_level") == "Critical" and c.get("status") != "Resolved"]
        answer_lines.append(f"Critical Incident Briefing (Jurisdiction: {jurisdiction_label}):")
        answer_lines.append(f"• {len(crit_inc)} active Critical consolidated incident(s) and {len(crit_comp)} Critical complaint(s).")
        for i, inc in enumerate(crit_inc[:5], 1):
            answer_lines.append(
                f"{i}. Incident #{inc['id']}: {inc['title']} — {inc['ward']} | Score {inc['priority_score']}/100 | {inc['complaint_count']} reports | Dept: {inc.get('department_name', 'Unassigned')} | Status: {inc['status']}"
            )
        if not crit_inc and crit_comp:
            for i, c in enumerate(crit_comp[:5], 1):
                answer_lines.append(f"{i}. Complaint #{c['id']}: {c['title']} ({c['ward']}) — {c['priority_score']}/100")
        policies = _rag_retrieve_policies("critical emergency sla safety protocol", top_k=2)
        sources = policies
        if policies:
            answer_lines.append(f"\nPolicy Guidance ({policies[0]['source']}): {policies[0]['content'][:220]}...")
        structured_data = {
            "chartType": "bar",
            "chartTitle": "Critical & High Incidents by Category",
            "chartData": [
                {"name": k, "value": v}
                for k, v in Counter(c["category"] for c in complaints if c["priority_level"] in ("Critical", "High")).most_common(6)
            ],
        }
        follow_ups = [
            "Recommend actions for unresolved incidents",
            "Compare department performance",
            "Find incidents pending for more than seven days",
        ]

    elif any(k in ql for k in ("pending", "7 days", "seven days", "overdue", "sla", "aged")):
        tools_used.extend(["tool_overdue_incidents(min_days=7)", "tool_rag_policy_search"])
        overdue = []
        for c in complaints:
            if c.get("status") not in ("Resolved",):
                days_open = (now - _parse_dt(c.get("created_at"))).total_seconds() / 86400.0
                if days_open >= 7.0:
                    overdue.append((days_open, c))
        overdue.sort(key=lambda x: -x[0])
        answer_lines.append(f"Incidents & Complaints Pending > 7 Days ({len(overdue)} found in {jurisdiction_label}):")
        for days_open, c in overdue[:6]:
            answer_lines.append(
                f"• #{c['id']} {c['title']} — Open {int(days_open)} days | {c['ward']} | {c['priority_level']} ({c['priority_score']}/100) | Assigned: {c.get('department_name') or 'Unassigned'}"
            )
        if not overdue:
            answer_lines.append("• No complaints currently exceed 7 days open in your authorized scope.")
        sources = _rag_retrieve_policies("sla repair deadline", top_k=2)
        structured_data = {
            "chartType": "bar",
            "chartTitle": "Age Distribution of Open Complaints (Days)",
            "chartData": [
                {"name": "< 2d", "value": sum(1 for c in complaints if c["status"] != "Resolved" and (now - _parse_dt(c["created_at"])).days < 2)},
                {"name": "2–7d", "value": sum(1 for c in complaints if c["status"] != "Resolved" and 2 <= (now - _parse_dt(c["created_at"])).days < 7)},
                {"name": "> 7d", "value": len(overdue)},
            ],
        }
        follow_ups = [
            "Recommend actions for unresolved incidents",
            "Show critical incidents in my jurisdiction",
            "Generate weekly report",
        ]

    elif any(k in ql for k in ("department", "compare", "workload", "performance")):
        tools_used.append("tool_department_performance(jurisdiction_scoped)")
        dept_stats = []
        for d in depts:
            dc = [c for c in complaints if c.get("department_id") == d["id"]]
            res = [c for c in dc if c.get("status") == "Resolved"]
            open_cnt = len(dc) - len(res)
            avg_h = 0.0
            if res:
                avg_h = sum(
                    max(1.0, (_parse_dt(c.get("resolved_at") or c.get("updated_at")) - _parse_dt(c["created_at"])).total_seconds() / 3600.0)
                    for c in res
                ) / len(res)
            dept_stats.append({
                "name": d["code"],
                "fullName": d["name"],
                "total": len(dc),
                "open": open_cnt,
                "resolved": len(res),
                "slaHours": d["sla_hours"],
                "avgResolutionHours": round(avg_h, 1),
            })
        answer_lines.append(f"Department Performance Comparison ({jurisdiction_label}):")
        for ds in dept_stats:
            answer_lines.append(
                f"• {ds['fullName']} ({ds['name']}): {ds['total']} total | {ds['open']} open | {ds['resolved']} resolved | SLA {ds['slaHours']}h"
            )
        structured_data = {
            "chartType": "bar",
            "chartTitle": "Open vs Resolved by Department",
            "chartData": [{"name": d["name"], "open": d["open"], "resolved": d["resolved"]} for d in dept_stats if d["total"] > 0],
        }
        follow_ups = [
            "Find incidents pending for more than seven days",
            "Show critical incidents in my jurisdiction",
            "Generate monthly report",
        ]

    elif any(k in ql for k in ("recurring", "drainage", "pothole", "water", "electricity", "garbage", "hotspot")):
        tools_used.extend(["tool_recurring_problems(jurisdiction_scoped)", "tool_rag_policy_search"])
        target_cat = None
        for cat in ("Drainage", "Potholes", "Roads", "Water Supply", "Electricity", "Garbage", "Streetlights", "Public Safety"):
            if cat.lower().split()[0] in effective_q:
                target_cat = cat
                break
        filt = [c for c in complaints if (not target_cat or c["category"] == target_cat)]
        by_ward = Counter(c["ward"] for c in filt)
        answer_lines.append(
            f"Recurring {target_cat or 'Civic'} Analysis ({len(filt)} records in {jurisdiction_label}):"
        )
        for ward, cnt in by_ward.most_common(5):
            answer_lines.append(f"• {ward}: {cnt} complaint(s)")
        rel_inc = [i for i in incidents if (not target_cat or i["category"] == target_cat)]
        if rel_inc:
            answer_lines.append("\nConsolidated Clusters:")
            for inc in rel_inc[:4]:
                answer_lines.append(f"• Cluster #{inc['id']}: {inc['title']} ({inc['complaint_count']} reports, {inc['status']})")
        sources = _rag_retrieve_policies(target_cat or ql, top_k=2)
        if sources:
            answer_lines.append(f"\nSOP Reference ({sources[0]['source']}): {sources[0]['content'][:220]}...")
        structured_data = {
            "chartType": "bar",
            "chartTitle": f"{target_cat or 'All'} Complaints by Ward",
            "chartData": [{"name": w.split("—")[-1].strip(), "value": v} for w, v in by_ward.most_common(6)],
        }
        follow_ups = [
            "Recommend actions for unresolved incidents",
            "What is the SLA policy for this category?",
            "Summarise this week's complaints",
        ]

    elif any(k in ql for k in ("week", "month", "summary", "summarise", "summarize", "report")):
        is_monthly = "month" in ql
        days_window = 30 if is_monthly else 7
        tools_used.extend([f"tool_period_summary(days={days_window})", "tool_rag_policy_search"])
        cutoff = now - timedelta(days=days_window)
        period_c = [c for c in complaints if _parse_dt(c.get("created_at")) >= cutoff]
        by_cat = Counter(c["category"] for c in period_c)
        resolved_cnt = sum(1 for c in period_c if c["status"] == "Resolved")
        crit_cnt = sum(1 for c in period_c if c["priority_level"] == "Critical")
        label = "Monthly" if is_monthly else "Weekly"
        answer_lines.append(f"CivicSense {label} Operations Report (Last {days_window} Days • {jurisdiction_label}):")
        answer_lines.append(f"• Complaints filed: {len(period_c)} (Critical: {crit_cnt}, Resolved: {resolved_cnt}, Active Incidents: {len(incidents)})")
        answer_lines.append("• Top categories: " + (", ".join(f"{k} ({v})" for k, v in by_cat.most_common(4)) or "None"))
        answer_lines.append("\n[Advisory report draft — requires authorised officer approval before official circulation]")
        sources = _rag_retrieve_policies("governance audit report", top_k=1)
        structured_data = {
            "chartType": "bar",
            "chartTitle": f"{label} Complaints by Category",
            "chartData": [{"name": k, "value": v} for k, v in by_cat.most_common(7)],
        }
        follow_ups = [
            "Compare department performance",
            "Show critical incidents in my jurisdiction",
            "Recommend actions for unresolved incidents",
        ]

    elif any(k in ql for k in ("recommend", "action", "unresolved")):
        tools_used.extend(["tool_recommended_actions(jurisdiction_scoped)", "tool_rag_policy_search"])
        unresolved = [c for c in complaints if c["status"] != "Resolved"][:5]
        answer_lines.append(f"Recommended Next Actions for Top Unresolved Cases ({jurisdiction_label}):")
        for idx, c in enumerate(unresolved, 1):
            answer_lines.append(
                f"{idx}. #{c['id']} {c['title']} ({c['priority_level']} {c['priority_score']}/100) → Route/Confirm {c.get('department_name') or 'Dept'}, dispatch inspection, update citizen status."
            )
        sources = _rag_retrieve_policies("sla emergency action", top_k=2)
        follow_ups = [
            "Find incidents pending for more than seven days",
            "Compare department performance",
            "Summarise this week's complaints",
        ]

    elif any(k in ql for k in ("policy", "sla", "guideline", "rule", "sop", "charter")):
        tools_used.append("tool_rag_policy_search(knowledge_base)")
        sources = _rag_retrieve_policies(q, top_k=3)
        if sources:
            answer_lines.append(f"Verified Policy Guidance from Knowledge Base (Top match: {sources[0]['title']}):")
            answer_lines.append(sources[0]["content"])
            answer_lines.append(f"\nCitation: {sources[0]['source']}")
        else:
            answer_lines.append("No matching policy document found in the verified Knowledge Base. Administrators can upload official documents under Admin → Knowledge Base.")
        follow_ups = [
            "Show critical incidents in my jurisdiction",
            "Find incidents pending for more than seven days",
            "Compare department performance",
        ]

    else:
        tools_used.extend(["tool_jurisdiction_overview", "tool_rag_policy_search"])
        crit_cnt = sum(1 for c in complaints if c["priority_level"] == "Critical" and c["status"] != "Resolved")
        top_cat = Counter(c["category"] for c in complaints).most_common(1)
        answer_lines.append(f"Jurisdiction Summary ({jurisdiction_label}):")
        answer_lines.append(f"• {len(complaints)} complaints & {len(incidents)} consolidated incidents accessible under your role ({user['role']}).")
        answer_lines.append(f"• {crit_cnt} active Critical cases require priority attention.")
        if top_cat:
            answer_lines.append(f"• Leading category: {top_cat[0][0]} ({top_cat[0][1]} reports).")
        sources = _rag_retrieve_policies(q, top_k=2)
        structured_data = {
            "chartType": "bar",
            "chartTitle": "Complaints by Status",
            "chartData": [{"name": k, "value": v} for k, v in Counter(c["status"] for c in complaints).items()],
        }
        follow_ups = [
            "Show critical incidents in my jurisdiction",
            "Identify recurring drainage problems",
            "Find incidents pending for more than seven days",
        ]

    answer_text = "\n".join(answer_lines)

    # Persist conversational memory
    db.insert(
        "INSERT INTO copilot_messages (conversation_id, role, content) VALUES (?, 'user', ?)",
        (conversation_id, q),
    )
    db.insert(
        """INSERT INTO copilot_messages (conversation_id, role, content, sources, tools_used, structured_data)
           VALUES (?, 'assistant', ?, ?, ?, ?)""",
        (
            conversation_id,
            answer_text,
            json.dumps(sources),
            json.dumps(tools_used),
            json.dumps(structured_data),
        ),
    )
    db.insert(
        """INSERT INTO ai_decision_logs (model, decision_type, input_summary, output_summary, explanation, confidence)
           VALUES ('Authority Copilot RAG + Safe Tools v3', 'Copilot Query', ?, ?, ?, 0.90)""",
        (
            q[:200],
            answer_text[:280],
            json.dumps({"tools_used": tools_used, "sources": [s["source"] for s in sources], "jurisdiction": jurisdiction_label}),
        ),
    )

    return {
        "conversation_id": conversation_id,
        "answer": answer_text,
        "sources": sources,
        "tools_used": tools_used,
        "structured_data": structured_data,
        "follow_ups": follow_ups,
        "disclaimer": "Copilot executes predefined permission-aware tools and verified KB retrieval only. No unrestricted SQL or automated status changes.",
    }
