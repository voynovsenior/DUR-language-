"""Adapter for unified scoped report."""
import sentinel_typed_checked_shift_comp as shared
PROFILE=shared.PROFILES[shared.X64]
def parse_module(ir,name):return shared.parse_module(ir,name,shared.X64)
def check(ir,obj,name):return shared.check(ir,obj,name,shared.X64)
