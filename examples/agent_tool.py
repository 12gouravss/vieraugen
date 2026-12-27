"""An action that an AI agent can call, but that runs only after people have approved it.

Start the API with the starter folder first (see README), then:  VIERAUGEN_KEY=your-key python examples/agent_tool.py
"""
import os

from vieraugen_client import NotApproved, VierAugen

va = VierAugen(os.environ.get("VIERAUGEN_URL", "http://localhost:8000"), os.environ["VIERAUGEN_KEY"])


@va.requires_approval("discount_request", timeout=600)
def give_discount(request_no: str, customer_id: str, customer: str, discount: float, reason: str):
    """Give a customer a discount."""
    print(f"Done: {customer} gets {discount} percent.")       # call your shop, CRM or ERP here


if __name__ == "__main__":
    try:
        give_discount("R-1", "C-1", "Beispiel GmbH", 8, "Large order in January")
    except NotApproved as e:
        print("Not done:", e)
