# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: E501  (the model's sample sentences, kept whole)
"""A scripted model for Big Picture (v0.19, M19.5), for the sample company's night: writes the
report freely in English or Hindi, copying the computed figures it is sent (owner, 15 Nov 2026:
"free writing, numbers checked"). Counts its calls. `wrong=True` adds one sentence with a figure
that isn't computed, for the check to drop."""

from __future__ import annotations

import json
from typing import Any

from othor.ai.gateway import ProviderReply

EN = {
    "one_line": "October looked flat, but South lost ₹1.4 Cr while West quietly made most of it back.",
    "summary": [
        "The total moved by only −₹0.19 Cr, which is why the fall in South is easy to miss. Three accounts carry 72% of it, and none of them has invoiced since 9 Oct.",
        "Underneath, 14 customers you still count as active have gone quiet, and four customers now hold 58% of the order book.",
        "If nothing changes, net revenue ends the year near ₹56.7 Cr, short of the ₹60 Cr goal.",
    ],
    "findings": [
        {
            "fact": "b1i1",
            "title": "South fell, and West made most of it back",
            "sentence": "South fell by ₹1.4 Cr while West grew by ₹1.21 Cr, so the company total barely moved.",
        },
        {
            "fact": "b1i2",
            "title": "Customers you count as active have gone quiet",
            "sentence": "14 customers still marked active haven’t invoiced in 90+ days. Together they were worth ₹3.6 Cr over the last 12 months.",
        },
        {
            "fact": "b1i3",
            "title": "Four customers now carry most of the order book",
            "sentence": "Four customers now hold 58% of the order book, up from 40% in April.",
        },
    ],
    "stakes_note": "Slower, less predictable delivery tends to turn into complaints.",
    "stakes": [
        {"fact": "b1i1", "desc": "of revenue South lost in October"},
        {"fact": "b1i2", "desc": "what the silent customers were worth"},
        {"fact": "b1i3", "desc": "of orders that rest on four customers"},
        {"fact": "b1i4", "desc": "what slower dispatch at Coimbatore puts at risk"},
    ],
    "look_first": [
        {
            "text": "Call Tessora EU and Ravira Exports: have they moved orders elsewhere, or are they on hold?",
            "fact": "b1i1",
        },
        {
            "text": "Go through the 14 silent customers with Sales and mark who has really left.",
            "fact": "b1i2",
        },
        {
            "text": "Ask Sales how the four customers holding 58% of the order book are spread across regions.",
            "fact": "b1i3",
        },
    ],
    "words": [
        {
            "term": "Forecast",
            "meaning": "Where a number is likely to go, worked out from its own past.",
        },
        {"term": "Range", "meaning": "Where the number will most likely land."},
        {"term": "Spread", "meaning": "How far apart the fastest and the slowest cases are."},
    ],
}
HI = {
    "one_line": "अक्टूबर सपाट दिखा, पर दक्षिण में ₹1.4 Cr की गिरावट आई और पश्चिम ने चुपचाप उसकी ज़्यादातर भरपाई कर दी।",
    "summary": [
        "कुल आंकड़ा सिर्फ़ −₹0.19 Cr बदला, इसीलिए दक्षिण की गिरावट आसानी से छूट जाती है। तीन खाते इसका 72% हिस्सा हैं, और 9 Oct के बाद उनमें से किसी ने बिल नहीं किया।",
        "नीचे दो चीज़ें बढ़ रही हैं: 14 ग्राहक जिन्हें आप सक्रिय मानते हैं, चुप हो गए हैं, और चार ग्राहकों के पास अब ऑर्डर बुक का 58% है।",
        "अगर कुछ नहीं बदला तो साल ₹56.7 Cr के आसपास ख़त्म होगा, ₹60 Cr के लक्ष्य से कम।",
    ],
    "findings": [
        {
            "fact": "b1i1",
            "title": "दक्षिण गिरा, पश्चिम ने ज़्यादातर भरपाई की",
            "sentence": "दक्षिण में ₹1.4 Cr की गिरावट आई और पश्चिम ₹1.21 Cr बढ़ा, इसलिए कुल आंकड़ा लगभग नहीं हिला।",
        },
        {
            "fact": "b1i2",
            "title": "जिन ग्राहकों को आप सक्रिय मानते हैं, वे चुप हैं",
            "sentence": "14 ग्राहकों ने 90+ दिनों से बिल नहीं किया; पिछले 12 महीनों में उनका मूल्य ₹3.6 Cr था।",
        },
        {
            "fact": "b1i3",
            "title": "ऑर्डर बुक अब चार ग्राहकों पर टिकी है",
            "sentence": "चार ग्राहकों के पास अब ऑर्डर बुक का 58% है, April में 40% था।",
        },
    ],
    "stakes_note": "देर से और अनिश्चित डिलीवरी अक्सर शिकायतों में बदलती है।",
    "stakes": [
        {"fact": "b1i1", "desc": "अक्टूबर में दक्षिण का घटा राजस्व"},
        {"fact": "b1i2", "desc": "चुप ग्राहकों का सालाना मूल्य"},
        {"fact": "b1i3", "desc": "चार ग्राहकों पर टिके ऑर्डर"},
        {"fact": "b1i4", "desc": "कोयंबटूर में धीमी डिलीवरी से जोखिम"},
    ],
    "look_first": [
        {
            "text": "Tessora EU और Ravira Exports से बात करें: क्या उन्होंने ऑर्डर कहीं और दिए हैं, या रोके हैं?",
            "fact": "b1i1",
        },
        {"text": "सेल्स के साथ 14 चुप ग्राहकों की सूची देखें और तय करें कि कौन सच में चला गया।", "fact": "b1i2"},
        {"text": "सेल्स से पूछें कि ऑर्डर बुक का 58% रखने वाले चार ग्राहक किन क्षेत्रों में हैं।", "fact": "b1i3"},
    ],
    "words": [
        {"term": "अनुमान", "meaning": "आगे संख्या कहाँ जा सकती है, उसके अपने पिछले आंकड़ों से निकाला गया।"},
        {"term": "दायरा", "meaning": "वह सीमा जिसमें संख्या के आने की सबसे ज़्यादा संभावना है।"},
        {"term": "फैलाव", "meaning": "सबसे तेज़ और सबसे धीमे मामलों के बीच का अंतर।"},
    ],
}
WRONG = "Four customers now hold 60% of the order book."  # 58% is the computed value


def report(inputs: dict[str, Any], wrong: bool = False) -> dict[str, Any]:
    out = json.loads(json.dumps(HI if inputs.get("language") == "Hindi" else EN))
    if wrong:
        out["findings"][2]["sentence"] = WRONG
    return out


class Fake:
    name, configured = "fake", True

    def __init__(self, wrong: bool = False) -> None:
        self.calls: list[dict[str, Any]] = []
        self.wrong = wrong

    def call(self, system, messages, schema, max_tokens=0):
        inputs = json.loads(messages[-1]["content"][-1]["text"])
        self.calls.append(inputs)
        out = report(inputs, self.wrong)
        return ProviderReply(json.dumps(out, ensure_ascii=False), "fake-model", 10, 10)
