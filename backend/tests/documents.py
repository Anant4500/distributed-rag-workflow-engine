"""Invented documents, built like real ones that were split, found or quoted wrongly."""

_RULE = "=" * 80


def _title(text: str) -> str:
    return f"{_RULE}\n{text}\n{_RULE}\n"


PROJECTS = f"""\
{_title("4. KEY PROJECTS & ROADMAP")}
Project Helios (Status: Beta Testing)
- Lead: Mira Sol (Principal Battery Engineer)
- Goal: Lighter battery pack with solid cells, so that the Skylark drone flies for 70 minutes.
- Target Release: Q2 2031.

Project Monsoon (Status: Live in two regions)
- Lead: Tomas Reed (Head of Forecasting)
- Goal: Local rain forecast that combines satellite images with the readings of our sensors.
- Accuracy: 88% for the next 48 hours, measured during the rainy season of 2030."""

HANDBOOK = f"""\
LARKFIELD ROBOTICS - KNOWLEDGE BASE AND COMPANY HANDBOOK
Document Version: 1.2
Last Updated: March 3, 2030

{_title("1. COMPANY OVERVIEW")}\
Larkfield Robotics builds drones, soil sensors and software for farms. It was founded in 2019 and
has 120 employees in three offices:
- Headquarters: Utrecht, Netherlands
- Hardware Lab: Porto, Portugal
- Sales Office: Lyon, France

Company Mission:
To give medium-sized farms precise measurements and machines that work on their own, so that they
need at least a quarter less water and still harvest more every year.

{_title("2. PRODUCT CATALOG")}
2.1 Skylark (Seeding and Spraying Drone)
- Payload: 20 kilograms, liquid or grain
- Flight Time: 45 minutes per battery
- Navigation: Satellite positioning with two receivers and laser obstacle detection
- Range: Up to 4 kilometers from the base station
- Price: $13,900 (includes two battery packs and a charging dock)
- Warranty: 2 years on the frame, 1 year on motors and batteries

2.2 SoilNode (Solar-Powered Sensor)
- Measures: Soil moisture, acidity, nutrients and the temperature of the ground.
- Connection: Long-range radio up to 9 kilometers, with a mobile network as a fallback.
- Power: Built-in solar panel and a battery of 3,000 mAh that lasts up to 20 days without sunlight.
- Price: $220 per unit, with discounts for orders of more than 50 units.
- Protection: Dust and water cannot get in, even if it lies 1.5 meters deep for 30 minutes.

2.3 FieldView (Analytics Software)
- Tier 1 (Starter): $45/month for up to 5 sensors and 100 acres.
- Tier 2 (Commercial): $190/month for up to 50 sensors, 1,000 acres and automatic flight paths.
- Tier 3 (Enterprise): Custom price for unlimited sensors, interfaces and personal support.

{_title("3. HR POLICIES & EMPLOYEE BENEFITS")}
3.1 Remote and Hybrid Work Policy
Employees in software and sales work in the office from Tuesday to Thursday. Monday and Friday are
optional. Engineers at the hardware lab must be there 5 days a week because of the equipment, the
safety rules and the shared machines.

3.2 Leave and Time Off
- Annual Paid Leave: 25 days per calendar year (2 days are added every month).
- Sick Leave: 11 days per calendar year (unused sick days are not kept).
- Parental Leave: 24 weeks of paid leave for the main caregiver, 5 weeks for the other one.
- Sabbatical: After 5 years without a break, everyone may take 4 weeks off, fully paid.

3.3 Travel and Expenses
- Daily Meal Allowance (Domestic): $24 per day.
- Daily Meal Allowance (International): $60 per day.
- Booking: Trains, flights and hotels are booked in the travel portal, in the cheapest class.
- Expense Deadline: Receipts must be uploaded to the portal within 14 days after the trip.
Expenses submitted after 30 days need the approval of a vice president.

{PROJECTS}

{_title("5. FREQUENTLY ASKED QUESTIONS")}
Q: Can the Skylark fly in heavy rain?
A: No. It tolerates light rain, but it lands by itself if the wind is faster than 35 km/h or if more
than 5 mm of rain fall per hour.

Q: Who helps with broken laptops?
A: Open a ticket in the help portal. A replacement takes at most 2 working days.
"""

LEAVE_POLICY = "Acme leave policy: 20 days per year."

# Eleven programs, like a lab file copied from a web page: titles and code begin with symbols that
# belong to that page's own font.
PROGRAMS = [
    "Implement Water Jug Problem",
    "Implement Tower of Hanoi",
    "Implement a Maze Solver",
    "Implement Breadth First Search",
    "Use a Queue to Print Binary Numbers",
    "Implement Sudoku Solver",
    "Solve the 8-Queens Problem",
    "Develop a Tic-Tac-Toe Player",
    "Design a Simple Expert System",
    "Implement Block World Planning",
    "Use Unification to Match Terms",
]
LAB = "\n\n".join(
    f"\uec02{number}. {title}\n\n\uec03def solve_{number}(state):\n"
    + "\n".join(
        f"    step_{step} = move(state, {number}, {step})" for step in range(8 + 5 * (number % 4))
    )
    + f"\n\nif __name__ == '__main__':\n    print(solve_{number}(start))"
    for number, title in enumerate(PROGRAMS, 1)
)
