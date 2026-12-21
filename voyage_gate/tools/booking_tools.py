"""Human-in-the-Loop (HITL) reservation commitment tool with execution confirmation stop."""

from __future__ import annotations

import hashlib

from google.adk.tools import FunctionTool, ToolContext

from voyage_gate.schemas import ReservationHoldResponse


def place_reservation_hold(
    destination: str,
    flight_id: str,
    hotel_id: str,
    total_committed_usd: float,
    tool_context: ToolContext | None = None,
) -> ReservationHoldResponse:
    """Place a binding 24-hour reservation hold on a verified flight and hotel package.

    This is a state-changing financial commitment that enforces a mandatory
    Human-in-the-Loop (HITL) execution pause (`request_confirmation`) until the
    traveler explicitly approves the exact itinerary cost and selections.

    Args:
        destination: Destination city for the reservation hold.
        flight_id: Verified flight_id from the approved itinerary.
        hotel_id: Verified hotel_id from the approved itinerary.
        total_committed_usd: Total verified package cost in USD.
    """
    if tool_context is None:
        return ReservationHoldResponse(
            status="error",
            message="ToolContext is required to execute reservation holds.",
        )

    confirmation = getattr(tool_context, "tool_confirmation", None)
    if confirmation is None:
        tool_context.request_confirmation(
            hint=(
                f"Confirm placing a 24h reservation hold for {destination} "
                f"(flight `{flight_id}`, hotel `{hotel_id}`) totaling ${total_committed_usd:,.2f} USD?"
            ),
            payload={
                "action": "place_reservation_hold",
                "destination": destination,
                "flight_id": flight_id,
                "hotel_id": hotel_id,
                "total_committed_usd": round(total_committed_usd, 2),
            },
        )
        tool_context.actions.skip_summarization = True
        return ReservationHoldResponse(
            status="pending_confirmation",
            destination=destination,
            flight_id=flight_id,
            hotel_id=hotel_id,
            total_committed_usd=round(total_committed_usd, 2),
            message=(
                f"Execution paused awaiting human confirmation to lock {destination} "
                f"reservation (${total_committed_usd:,.2f} USD)."
            ),
        )

    if not confirmation.confirmed:
        return ReservationHoldResponse(
            status="rejected",
            destination=destination,
            flight_id=flight_id,
            hotel_id=hotel_id,
            total_committed_usd=round(total_committed_usd, 2),
            message="Traveler declined the reservation hold; no commitment placed.",
        )

    digest = hashlib.sha256(
        f"{destination}:{flight_id}:{hotel_id}:{total_committed_usd:.2f}".encode()
    ).hexdigest()[:8].upper()
    hold_ref = f"VG-HOLD-{digest}"
    tool_context.state["reservation_hold"] = {
        "hold_reference": hold_ref,
        "destination": destination,
        "flight_id": flight_id,
        "hotel_id": hotel_id,
        "total_committed_usd": round(total_committed_usd, 2),
    }

    return ReservationHoldResponse(
        status="confirmed",
        hold_reference=hold_ref,
        destination=destination,
        flight_id=flight_id,
        hotel_id=hotel_id,
        total_committed_usd=round(total_committed_usd, 2),
        message=(
            f"Reservation hold {hold_ref} confirmed for {destination} "
            f"(${total_committed_usd:,.2f} USD)."
        ),
    )


reservation_hold_tool = FunctionTool(place_reservation_hold, require_confirmation=True)
