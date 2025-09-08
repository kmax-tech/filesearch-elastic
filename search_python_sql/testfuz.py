from rapidfuzz import process, fuzz

# Your choices
choices = ["apple", "banana", "grape", "orange", "pineapple"]

# Extract top 3 matches for the query "aple"
results = process.extract("aple", choices, scorer=fuzz.ratio, limit=3)
resultsw = process.extract("aple", choices, scorer=fuzz.WRatio, score_cutoff=70)

print(results)
print(resultsw)
