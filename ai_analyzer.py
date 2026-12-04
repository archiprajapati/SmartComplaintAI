
import re


CATEGORIES = {
    "Payment": [
        "payment", "paid", "refund", "transaction",
        "billing", "bill", "charged", "money",
        "upi", "debit", "credit", "invoice",
        "double payment", "charged twice"
    ],

    "Delivery": [
        "delivery", "delivered", "shipment",
        "shipping", "parcel", "package",
        "courier", "tracking", "late delivery",
        "not received", "damaged package"
    ],

    "Service": [
        "service", "staff", "employee",
        "customer support", "support",
        "representative", "behaviour",
        "rude", "response", "complaint"
    ],

    "Technical": [
        "technical", "website", "application",
        "app", "login", "password",
        "error", "bug", "crash",
        "not working", "failed", "server",
        "loading", "software"
    ]
}


POSITIVE_WORDS = [
    "good", "great", "excellent", "happy",
    "satisfied", "helpful", "resolved",
    "fast", "wonderful", "perfect",
    "thank", "appreciate", "love"
]


NEGATIVE_WORDS = [
    "bad", "poor", "worst", "angry",
    "disappointed", "unhappy", "terrible",
    "fraud", "stolen", "damaged",
    "delayed", "late", "failed",
    "problem", "issue", "not working",
    "useless", "rude", "hacked"
]


HIGH_PRIORITY_WORDS = [
    "fraud", "unauthorized", "hacked",
    "stolen", "security breach",
    "emergency", "urgent", "charged twice"
]


MEDIUM_PRIORITY_WORDS = [
    "refund", "delay", "damaged",
    "error", "failed", "not working",
    "problem", "issue"
]


def count_matches(text, keywords):
    count = 0

    for keyword in keywords:
        pattern = r"\b" + re.escape(keyword) + r"\b"

        if re.search(pattern, text):
            count += 1

    return count


def predict_category(text):

    scores = {}

    for category, keywords in CATEGORIES.items():
        scores[category] = count_matches(text, keywords)

    best_category = max(scores, key=scores.get)
    best_score = scores[best_category]

    if best_score == 0:
        return "Other", 35.0

    total_score = sum(scores.values())

    confidence = (best_score / total_score) * 100

    return best_category, round(confidence, 2)


def predict_priority(text):

    if count_matches(text, HIGH_PRIORITY_WORDS) > 0:
        return "High"

    if count_matches(text, MEDIUM_PRIORITY_WORDS) > 0:
        return "Medium"

    return "Low"


def predict_sentiment(text):

    positive_count = count_matches(text, POSITIVE_WORDS)
    negative_count = count_matches(text, NEGATIVE_WORDS)

    if positive_count > negative_count:
        return "Positive"

    if negative_count > positive_count:
        return "Negative"

    return "Neutral"


def analyze_complaint(complaint_text):

    if not complaint_text or not complaint_text.strip():
        raise ValueError("Complaint cannot be empty.")

    text = complaint_text.strip().lower()[:3000]

    category, confidence = predict_category(text)

    priority = predict_priority(text)

    sentiment = predict_sentiment(text)

    return {
        "category": category,
        "priority": priority,
        "sentiment": sentiment,
        "confidence_score": confidence,
        "requires_review": confidence < 50
    }
