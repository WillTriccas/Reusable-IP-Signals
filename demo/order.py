import json
import sys

request = json.load(sys.stdin)
prices = request["prices"]
print(json.dumps({"error": "negative price"} if any(price < 0 for price in prices)
                 else {"total": sum(prices)}))
