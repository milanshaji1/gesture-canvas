"""scenedirector: natural language -> schema-verified scene parameters.

Deliberately dependency-light (stdlib + requests) so the same package imports
cleanly inside TouchDesigner's embedded Python, which bundles requests but
cannot easily install the anthropic SDK.
"""
__version__ = "0.1.0"
