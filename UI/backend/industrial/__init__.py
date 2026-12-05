"""MachineX industrial-intelligence extension (local development branch).

Modules:
  common      request parsing, as_of boundary, provenance labels
  oee_math    pure interval and OEE / reliability mathematics (no database)
  migrate     non-destructive schema v4 migration + derived tables
  generator   reproducible operational-scenario generator
  analytics   dashboard, telemetry, explorer, lifecycle
  risk        explainable risk score and chronological evaluation
  operations  machine states, downtime, OEE, reliability, scenarios API
  planning    maintenance calendar, technicians, plan validation
  network     supply-dependency network and factory layouts
  dbinfo      database analytics (row counts, plans, ER metadata)
  routes      the route table app.py merges into its own
"""
