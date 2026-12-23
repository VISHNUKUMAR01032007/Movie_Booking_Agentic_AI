"""Finds what the user wants. Clear requests use keywords; the rest go to Groq."""
import os
import re

INTENTS = ["book", "cancel", "details", "movies", "human", "bye", "other"]
MODELS = ["qwen/qwen3.8-27b", "openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def keyword_intent(text):
    t = text.lower()
    rules = [
        ("other", r"hacker|password|all (tickets|customers)|every ticket|database|drop table|delete the"),
        ("human", r"angry|frustrat|nobody|worst|human|complaint|immediate"),
        ("cancel", r"cancel"),
        ("details", r"\bt\d{3,}\b|my (ticket|booking)|ticket details|booking details"),
        ("book", r"\bbook(?!ing details)"),
        ("movies", r"movie|film|padam|price|rate|evlo|show ?tim|timing|available"),
        ("bye", r"^\W*(thanks?|thank you|bye|ok(ay)?|nandri)\W*$"),
    ]
    return next((name for name, pattern in rules if re.search(pattern, t)), None)


def intent(text):
    found = keyword_intent(text)
    if found or not os.environ.get("GROQ_API_KEY"):
        return found or "other"
    from groq import Groq
    client = Groq(max_retries=0, timeout=15)
    prompt = (
        "Classify a movie ticket chatbot message (English, Tamil or Tanglish). "
        "book = wants a new ticket; cancel = cancel a ticket; details = about their existing ticket; "
        "movies = which movies, prices or show times; human = angry or wants a person; "
        "bye = ending the chat; other = unrelated or unsafe. "
        f"Reply with one word from: {', '.join(INTENTS)}."
    )
    for model in MODELS:  # try the next model on any API error
        try:
            reply = client.chat.completions.create(
                model=model, temperature=0,
                messages=[{"role": "system", "content": prompt},
                          {"role": "user", "content": text[:500]}],
            ).choices[0].message.content.strip().lower()
            words = re.findall(r"[a-z]+", reply)
            if words and words[-1] in INTENTS:
                return words[-1]
        except Exception as error:
            print(f"Groq {model} failed: {type(error).__name__}")
    return "other"
