"""One fictional dispatcher roster. Each new run gets its own isolated copy."""
TECHS = ["Arjun Das", "Nisha Roy", "Farhan Ali"]
# List order fills the three technicians in each window, starting at 09:00.
CUSTOMERS = [
    ("Anu Sharma", "Refrigerator"), ("Ravi Jain", "Washing machine"),
    ("Meera Soni", "Air conditioner"), ("Kabir Shah", "Water purifier"),
    ("Asha Verma", "Microwave"), ("Imran Khan", "Dishwasher"),
    ("Dev Joshi", "Air conditioner"), ("Ira Singh", "Washing machine"),
    ("Nitin Rao", "Refrigerator"), ("Pooja Jain", "Water heater"),
]
# The waiting customer's reply is simulated only when a matching vacancy opens.
WAITING = [
    ("Neha Yadav", "Fan", "09", "Motor stopped", "Library gate", True),
    ("Ritu Sen", "Microwave", "11", "No heat", "Blue tower", False),
    ("Vijay Lal", "Refrigerator", "11", "Water leak", "City park", True),
    ("Alia Das", "Dishwasher", "14", "Poor drainage", "East market", True),
]

# These are inputs, not saved outcomes. The UI submits them to the ordinary event API.
SAMPLE = {
    "V01": [("key", "1"), ("text", "फ्रिज ठंडा नहीं हो रहा है, मेट्रो गेट 2 के पास, सुबह 9 से 11 बजे।")],
    "V02": [("key", "2")],
    "V03": [("key", "7")],
    "V04": [("no_answer", "")],
    "V05": [("key", "1"), ("text", "Actually, I will not be home")],
    "V06": [("key", "3"), ("text", "Come sometime after lunch, maybe")],
    "V07": [("key", "3"), ("text", "AC leaking, near City Mall, 9 to 11 am")],
    "V08": [("key", "1"), ("text", "There’s a burning smell from the washing machine")],
    "V09": [("key", "1"), ("text", "How much will the repair cost?")],
    "V10": [("text", "Do not call me again")],
}
