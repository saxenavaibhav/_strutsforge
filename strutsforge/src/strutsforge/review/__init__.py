"""Post-migration review — deterministic Struts-residue detection (zero AI).

The :mod:`strutsforge.review.residue` scanner walks a migrated Spring Boot
project and reports any remaining Struts 1 constructs. It is the deterministic
backbone the AI migration-reviewer agent reasons over; it requires no AI and no
network access (constraint: deterministic engine must run with zero AI).
"""
