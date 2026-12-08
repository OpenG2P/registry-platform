"""TEST-ONLY Ed25519 key for functional-gate partner / consent signing.

Same pattern as registry-platform/test/sanity — never use for real partners.
"""

TEST_PRIVATE_KEY_PEM = """-----BEGIN PRIVATE KEY-----
MC4CAQAwBQYDK2VwBCIEIEzzrTrPbzYjc2k3BCPMcK6vaULPtmvxVo2EdKjSTW3a
-----END PRIVATE KEY-----
"""

# sender_id "func_partner" → PARTNER_FUNC_PARTNER
DEFAULT_PARTNER_ID = "PARTNER_FUNC_PARTNER"
DEFAULT_KID = "func-partner-1"
DEFAULT_SENDER_ID = "func_partner"
DEFAULT_CM_AUDIENCE = "FUNC_GATE_PARTNER"
DEFAULT_CONTROLLER_ID = "func-gate-controller"
DEFAULT_PURPOSE = "share_individual_profile"

# Registry data-scope catalogue (section mnemonics); bare names match an empty
# consent_data_controller on the partner-api compose gate.
DEFAULT_DATA_SCOPES = ["individual_demographic_details"]
# Sections outside the consented scopes (used to assert field-level clamping).
DEFAULT_DENIED_SCOPES = ["livelihood_and_employment", "individual_identifier"]
