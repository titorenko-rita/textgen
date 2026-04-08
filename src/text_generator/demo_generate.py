from src.text_generator import BirthdayGenerator, GenerateRequest

gen = BirthdayGenerator()

req = GenerateRequest(
    contact_id=1,
    name="Маргарита",
    style="business",
    channel="telegram",
    holiday_id="birthday",
    holiday_name="днём рождения",
)

res1 = gen.generate(req)
print(res1.rendered_text)
print("cache_hit:", res1.cache_hit, "grammar:", res1.grammar_score)

res2 = gen.generate(req)
print(res2.rendered_text)
print("cache_hit:", res2.cache_hit, "grammar:", res2.grammar_score)
