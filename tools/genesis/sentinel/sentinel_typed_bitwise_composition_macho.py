"""Adapter for the unified scoped report."""
import sentinel_typed_bitwise_composition as shared
PROFILE=shared.PROFILES[shared.ARM]
def parse_module(ir,name):return shared.parse_module(ir,name,shared.ARM)
def check(ir,obj,name):return shared.check(ir,obj,name,shared.ARM)
