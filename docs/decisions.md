# Architecture decision records

## ADR-001: Start with a modular monolith

**Decision:** Use one FastAPI application with independently designed modules.

**Reason:** A beginner portfolio project benefits from clear seams without the operational cost of microservices.

## ADR-002: Simulate payments first

**Decision:** Do not integrate a real payment provider in the first milestone.

**Reason:** Prove domain behavior and testability without handling real funds or sensitive payment credentials.

## ADR-003: Represent money in minor units

**Decision:** Use integer minor units and an explicit currency code.

**Reason:** Avoid floating-point rounding errors in monetary calculations.

## ADR-004: Keep provider operations behind an interface

**Decision:** Orchestration depends on PaymentProvider, not a specific provider SDK.

**Reason:** A second adapter should be possible without changing consumer applications.
