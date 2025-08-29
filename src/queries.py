HARRIS_LOCATION = "Houston,Texas,United States"

BASE_QUERIES = [
  '("coming soon" OR "soft opening" OR "grand opening") restaurant "Houston"',
  '("opening in September" OR "opening in October") restaurant "Houston"',
  'site:houston.eater.com ("coming soon" OR opening)',
  'site:communityimpact.com/houston ("coming soon" OR opening)',
  'site:houstonchronicle.com ("restaurant opening" OR "coming soon")',
  '"liquor license" OR TABC "Houston" restaurant',
]

SUBURBS = [
 "Pasadena","Baytown","Bellaire","West University Place","South Houston",
 "Deer Park","La Porte","Galena Park","Jacinto City","Humble","Jersey Village",
 "Spring Valley Village","Hedwig Village","Hunters Creek Village","Piney Point Village",
 "Bunker Hill Village","Tomball","Katy","Seabrook","El Lago","Southside Place"
]

def harris_queries():
    q = BASE_QUERIES.copy()
    for city in SUBURBS:
        q.append(f'("coming soon" OR opening) restaurant "{city}"')
    return q
