#!/usr/bin/env python3
"""Run agent.py against a Groq-backed model (tool-calling)."""
import json
import os
import sys

from dotenv import load_dotenv
from groq import Groq

import agent

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), ".env"))

MODEL = os.environ.get("GROQ_MODEL") or os.environ.get("LLM_MODEL") or "openai/gpt-oss-20b"
# .env in this workspace uses OQ_API_KEY (typo); accept GROQ_API_KEY too.
API_KEY = os.environ.get("GROQ_API_KEY") or os.environ.get("OQ_API_KEY")


def ask_model(messages):
    client = Groq(api_key=API_KEY)
    resp = client.chat.completions.create(
        model=MODEL,
        messages=messages,
        tools=agent.tools.SCHEMAS,
        temperature=0,
    )
    return resp.choices[0].message


def ask_human(name, args, revision):
    if os.environ.get("AGENT_AUTO_APPROVE") == "1":
        print(f"AUTO-APPROVE: {name} {json.dumps(args)} rev={revision}")
        return True
    print(f"\nPROPOSED CHANGE: {name} {json.dumps(args)}")
    print(f"Namespace: {agent.tools.NAMESPACE}   Current revision: {revision}")
    return input("Type 'yes' to run it: ").strip() == "yes"


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit('usage: python run_agent_groq.py <deployment> "<symptom>"')
    db = agent.open_log(os.environ.get("AGENT_DB", "runs.db"))
    print(run := agent.run(sys.argv[2], sys.argv[1], ask=ask_model, approver=ask_human, db=db))
