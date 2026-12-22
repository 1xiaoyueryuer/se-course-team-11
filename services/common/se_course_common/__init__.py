"""Shared infrastructure for the campus consultation microservices.

Only cross-service concerns live here: unified error envelope, JWT helpers,
internal token verification, the identity service client and service app wiring.
Business rules stay inside each service package.
"""
