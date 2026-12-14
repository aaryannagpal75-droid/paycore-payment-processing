# Initial payment lifecycle

Initial states:

- pending
- authorized
- requires_action (reserved for a future authentication flow)
- failed
- cancelled (future operation)

The first vertical slice creates a pending payment and asks the simulated provider to authorize it. A successful result moves it to authorized; a simulated decline moves it to failed.

Authorization is not capture, settlement, or proof that funds have moved. Capture and settlement will be modeled separately in later milestones.
