"""Settings shared by every agent. Change the model in one place."""

MODEL = "claude-sonnet-5-5"

# Hard ceiling per agent run, in USD. The SDK stops the run if it is exceeded.
MAX_BUDGET_USD = 0.50

# The Builder writes code and the Analyzer reads whole web pages: both need more room.
BUILDER_BUDGET_USD = 1.00
ANALYZER_BUDGET_USD = 2.00

# Desk research reads many web pages.
RESEARCH_BUDGET_USD = 1.50

# The Discovery Lead makes autopilot's judgement calls at the gates (e.g. the shortlist).
LEAD_BUDGET_USD = 0.30

# A generated scenario is one long, structured answer plus transcripts.
SCENARIO_BUDGET_USD = 1.50

# Practice Coach: one simulated-customer reply, one coaching reply, one session review.
SIMULATOR_BUDGET_USD = 0.10
COACH_BUDGET_USD = 0.30
LEARNING_COACH_BUDGET_USD = 0.50
