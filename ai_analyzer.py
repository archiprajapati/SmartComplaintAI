
from transformers import pipeline

CATEGORY_MODEL = "valhalla/distilbart-mnli-12-1"
SENTIMENT_MODEL = "distilbert/distilbert-base-uncased-finetuned-sst-2-english"

CATEGORIES = [
    "Payment",
    "Delivery",
    "Service",
    "Technical",
    "Other"
]

_category_classifier = None
_sentiment_classifier = None


def load_ai_models():
    global _category_classifier, _sentiment_classifier

    if _category_classifier is None:
        _category_classifier = pipeline(
            "zero-shot-classification",
            model=CATEGORY_MODEL,
            device=-1
        )

    if _sentiment_classifier is None:
        _sentiment_classifier = pipeline(
            "sentiment-analysis",
            model=SENTIMENT_MODEL,
            device=-1
        )


def predict_priority(text):
    text = text.lower()

    high_words = [
        "fraud", "unauthorized", "hacked",
        "stolen", "security breach",
        "emergency", "urgent", "charged twice"
    ]

    medium_words = [
        "refund", "delay", "damaged",
        "error", "failed", "not working",
        "problem", "issue"
    ]

    if any(word in text for word in high_words):
        return "High"

    if any(word in text for word in medium_words):
        return "Medium"

    return "Low"


def analyze_complaint(complaint_text):

    if not complaint_text or not complaint_text.strip():
        raise ValueError("Complaint cannot be empty.")

    load_ai_models()

    text = complaint_text.strip()[:3000]

    category_result = _category_classifier(
        text,
        candidate_labels=CATEGORIES,
        hypothesis_template="This customer complaint is about {}.",
        multi_label=False
    )

    category = category_result["labels"][0]

    confidence = round(
        float(category_result["scores"][0]) * 100,
        2
    )

    sentiment_result = _sentiment_classifier(text)[0]

    sentiment_label = sentiment_result["label"]

    if sentiment_result["score"] < 0.65:
        sentiment = "Neutral"
    elif sentiment_label == "POSITIVE":
        sentiment = "Positive"
    else:
        sentiment = "Negative"

    priority = predict_priority(text)

    return {
        "category": category,
        "priority": priority,
        "sentiment": sentiment,
        "confidence_score": confidence,
        "requires_review": confidence < 50
    }
