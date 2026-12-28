from app.services.lead_qualification_service import classify_customer_enquiry

test_cases = [
    ("What is the price of laser treatment?", True, "pricing"),
    ("Quanto custa o tratamento?", True, "pricing"),
    ("I want to book a consultation.", True, "consultation"),
    ("Quero agendar uma consulta.", True, "consultation"),
    ("Can someone from the clinic call me?", True, "human_contact"),
    ("Quero falar com a equipe da clínica.", True, "human_contact"),
    ("What is laser treatment?", False, None),
    ("What are the benefits of this treatment?", False, None),
    ("Tell me about skin care.", False, None),
    ("", False, None),
]

for message, expected_qualifies, expected_type in test_cases:
    result = classify_customer_enquiry(message)
    assert result.qualifies is expected_qualifies, message
    assert result.enquiry_type == expected_type, message
    print(
        f"PASS | {message!r} | "
        f"{result.qualifies} | {result.enquiry_type}"
    )

print("\nAll qualification checks passed.")
