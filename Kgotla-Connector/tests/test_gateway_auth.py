import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from pydantic import ValidationError

import main


class GatewayAuthenticationTests(unittest.TestCase):
    SECRET = "test-gateway-secret-0123456789abcdef"

    def setUp(self):
        self.original_gateway_secret = main.LEADFLOW_GATEWAY_SECRET
        self.lead = main.LeadForm(
            name="Test Customer",
            phone="+27123456789",
            email="customer@example.com",
            company_or_school="Test Company",
            need="Testing a website enquiry",
            consent=True,
        )

    def tearDown(self):
        main.LEADFLOW_GATEWAY_SECRET = self.original_gateway_secret

    def assert_zoho_not_contacted(self, token_mock, crm_mock):
        token_mock.assert_not_called()
        crm_mock.assert_not_called()

    def test_unexpected_field_rejected_by_lead_model(self):
        valid_data = {
            "name": "Test Customer",
            "phone": "+27123456789",
            "email": "customer@example.com",
            "company_or_school": "Test Company",
            "need": "Testing a website enquiry",
            "consent": True,
        }

        accepted = main.LeadForm(**valid_data)
        self.assertEqual(accepted.name, "Test Customer")

        with self.assertRaises(ValidationError) as raised:
            main.LeadForm(**{
                **valid_data,
                "unexpected_field": "must be rejected",
            })

        self.assertIn(
            "unexpected_field",
            str(raised.exception),
        )

    @patch("main.requests.post")
    @patch("main.get_zoho_access_token")
    def test_valid_key_allows_existing_crm_flow(self, token_mock, crm_mock):
        main.LEADFLOW_GATEWAY_SECRET = self.SECRET
        token_mock.return_value = "mock-zoho-access-token"

        response = Mock()
        response.status_code = 201
        response.json.return_value = {
            "data": [
                {
                    "status": "success",
                    "details": {"id": "mock-lead-123"},
                }
            ]
        }
        crm_mock.return_value = response

        result = main.capture_lead(self.lead, gateway_key=self.SECRET)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["zoho_id"], "mock-lead-123")
        token_mock.assert_called_once_with()
        crm_mock.assert_called_once()

        submitted = crm_mock.call_args.kwargs["json"]["data"][0]
        self.assertEqual(submitted["First_Name"], "Test")
        self.assertEqual(submitted["Last_Name"], "Customer")
        self.assertEqual(submitted["Company"], "Test Company")

    @patch("main.requests.post")
    @patch("main.get_zoho_access_token")
    def test_incorrect_key_rejected_before_zoho(self, token_mock, crm_mock):
        main.LEADFLOW_GATEWAY_SECRET = self.SECRET

        with self.assertRaises(HTTPException) as raised:
            main.capture_lead(self.lead, gateway_key="incorrect-key")

        self.assertEqual(raised.exception.status_code, 401)
        self.assert_zoho_not_contacted(token_mock, crm_mock)

    @patch("main.requests.post")
    @patch("main.get_zoho_access_token")
    def test_missing_key_rejected_before_zoho(self, token_mock, crm_mock):
        main.LEADFLOW_GATEWAY_SECRET = self.SECRET

        with self.assertRaises(HTTPException) as raised:
            main.capture_lead(self.lead, gateway_key=None)

        self.assertEqual(raised.exception.status_code, 401)
        self.assert_zoho_not_contacted(token_mock, crm_mock)

    @patch("main.requests.post")
    @patch("main.get_zoho_access_token")
    def test_unconfigured_secret_rejected_before_zoho(
        self, token_mock, crm_mock
    ):
        main.LEADFLOW_GATEWAY_SECRET = ""

        with self.assertRaises(HTTPException) as raised:
            main.capture_lead(self.lead, gateway_key=self.SECRET)

        self.assertEqual(raised.exception.status_code, 503)
        self.assert_zoho_not_contacted(token_mock, crm_mock)

    @patch("main.requests.post")
    @patch("main.get_zoho_access_token")
    def test_short_configured_secret_rejected_before_zoho(
        self, token_mock, crm_mock
    ):
        main.LEADFLOW_GATEWAY_SECRET = "too-short"

        with self.assertRaises(HTTPException) as raised:
            main.capture_lead(self.lead, gateway_key="too-short")

        self.assertEqual(raised.exception.status_code, 503)
        self.assert_zoho_not_contacted(token_mock, crm_mock)

    @patch("main.requests.post")
    @patch("main.get_zoho_access_token")
    def test_non_ascii_key_rejected_before_zoho(self, token_mock, crm_mock):
        main.LEADFLOW_GATEWAY_SECRET = self.SECRET

        with self.assertRaises(HTTPException) as raised:
            main.capture_lead(self.lead, gateway_key="clé-non-valide")

        self.assertEqual(raised.exception.status_code, 401)
        self.assert_zoho_not_contacted(token_mock, crm_mock)


class ZohoResponseValidationTests(unittest.TestCase):
    SECRET = "test-gateway-secret-0123456789abcdef"

    def setUp(self):
        self.original_gateway_secret = main.LEADFLOW_GATEWAY_SECRET
        main.LEADFLOW_GATEWAY_SECRET = self.SECRET
        self.lead = main.LeadForm(
            name="Test Customer",
            phone="+27123456789",
            email="customer@example.com",
            company_or_school="Test Company",
            need="Testing response validation",
            consent=True,
        )

    def tearDown(self):
        main.LEADFLOW_GATEWAY_SECRET = self.original_gateway_secret

    def assert_malformed_response_rejected(self, payload=None, malformed_json=False):
        response = Mock()
        response.status_code = 201

        if malformed_json:
            response.json.side_effect = ValueError("invalid JSON")
        else:
            response.json.return_value = payload

        with patch("main.get_zoho_access_token", return_value="mock-token"), \
             patch("main.requests.post", return_value=response) as crm_mock:
            with self.assertRaises(HTTPException) as raised:
                main.capture_lead(self.lead, gateway_key=self.SECRET)

        self.assertEqual(raised.exception.status_code, 502)
        self.assertEqual(
            raised.exception.detail,
            "Zoho CRM could not confirm lead creation",
        )
        crm_mock.assert_called_once()

    def test_non_dictionary_response_rejected(self):
        self.assert_malformed_response_rejected(["unexpected"])

    def test_data_not_a_list_rejected(self):
        self.assert_malformed_response_rejected({"data": {"status": "success"}})

    def test_empty_data_rejected(self):
        self.assert_malformed_response_rejected({"data": []})

    def test_non_dictionary_record_rejected(self):
        self.assert_malformed_response_rejected({"data": ["unexpected"]})

    def test_missing_details_rejected(self):
        self.assert_malformed_response_rejected({
            "data": [{"status": "success"}]
        })

    def test_non_dictionary_details_rejected(self):
        self.assert_malformed_response_rejected({
            "data": [{"status": "success", "details": []}]
        })

    def test_missing_zoho_id_rejected(self):
        self.assert_malformed_response_rejected({
            "data": [{"status": "success", "details": {}}]
        })

    def test_empty_zoho_id_rejected(self):
        self.assert_malformed_response_rejected({
            "data": [{"status": "success", "details": {"id": "  "}}]
        })

    def test_malformed_json_rejected(self):
        self.assert_malformed_response_rejected(malformed_json=True)

    def test_valid_response_returns_confirmed_zoho_id(self):
        response = Mock()
        response.status_code = 201
        response.json.return_value = {
            "data": [{
                "status": "success",
                "details": {"id": "confirmed-lead-456"},
            }]
        }

        with patch("main.get_zoho_access_token", return_value="mock-token"), \
             patch("main.requests.post", return_value=response) as crm_mock:
            result = main.capture_lead(self.lead, gateway_key=self.SECRET)

        self.assertEqual(result["status"], "success")
        self.assertEqual(result["zoho_id"], "confirmed-lead-456")
        crm_mock.assert_called_once()


if __name__ == "__main__":
    unittest.main()
