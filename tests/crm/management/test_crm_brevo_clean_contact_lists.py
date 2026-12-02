from io import StringIO
from unittest.mock import call, patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from lemarche.utils.apis.api_brevo import BrevoApiError
from tests.users.factories import UserFactory


@override_settings(BREVO_CL_SIGNUP_BUYER_ID=10, BREVO_CL_SIGNUP_SIAE_ID=27)
@patch("lemarche.crm.management.commands.crm_brevo_clean_contact_lists.api_brevo.BrevoContactsApiClient")
class CrmBrevoCleanContactListsCommandTest(TestCase):
    def setUp(self):
        self.buyer = UserFactory(email="buyer@example.com", kind="BUYER", brevo_contact_id=1)
        self.siae_user = UserFactory(email="siae@example.com", kind="SIAE", brevo_contact_id=2)
        self.inactive_user = UserFactory(email="inactive@example.com", is_active=False, brevo_contact_id=3)
        # changed email since added to Brevo with "old@example.com"
        self.user_with_new_email = UserFactory(email="new@example.com", brevo_contact_id=4)
        self.contacts = {
            10: {"Buyer@Example.com": 1, "inactive@example.com": 3, "old@example.com": 4},
            27: {"siae@example.com": 2, "stranger@example.com": 5},
        }

    def run_command(self, mock_client, *args):
        mock_client.return_value.get_contacts_from_list.side_effect = lambda list_id: self.contacts[list_id]
        out = StringIO()
        call_command("crm_brevo_clean_contact_lists", *args, stdout=out)
        return out.getvalue()

    def test_removes_emails_not_belonging_to_an_active_user(self, mock_client):
        output = self.run_command(mock_client)

        self.assertEqual(
            mock_client.return_value.get_contacts_from_list.call_args_list, [call(list_id=10), call(list_id=27)]
        )
        self.assertEqual(
            mock_client.return_value.remove_contact_from_list.call_args_list,
            [
                call("inactive@example.com", 10),
                call("old@example.com", 10),
                call("stranger@example.com", 27),
            ],
        )
        self.assertIn(
            "Cleaning Brevo contact lists : List 10: 3 contacts, removing 2 not belonging to an active user", output
        )
        self.assertIn(
            "Cleaning Brevo contact lists : List 27: 2 contacts, removing 1 not belonging to an active user", output
        )

    def test_resets_the_brevo_contact_id_of_the_removed_users(self, mock_client):
        self.run_command(mock_client)

        for user in [self.inactive_user, self.user_with_new_email]:
            user.refresh_from_db()
            self.assertIsNone(user.brevo_contact_id)
        for user, brevo_contact_id in [(self.buyer, 1), (self.siae_user, 2)]:
            user.refresh_from_db()
            self.assertEqual(user.brevo_contact_id, brevo_contact_id)

    def test_dry_run(self, mock_client):
        output = self.run_command(mock_client, "--dry-run")

        mock_client.return_value.remove_contact_from_list.assert_not_called()
        self.inactive_user.refresh_from_db()
        self.assertEqual(self.inactive_user.brevo_contact_id, 3)
        self.assertIn("Cleaning Brevo contact lists : dry run mode", output)
        self.assertIn(
            "Cleaning Brevo contact lists : List 10: 3 contacts, removing 2 not belonging to an active user", output
        )
        self.assertIn(
            "Cleaning Brevo contact lists : List 27: 2 contacts, removing 1 not belonging to an active user", output
        )

    def test_brevo_error_is_counted_and_does_not_stop_the_cleaning(self, mock_client):
        def remove_contact_from_list(email, list_id):
            if email == "inactive@example.com":
                raise BrevoApiError("Brevo is down")

        mock_client.return_value.remove_contact_from_list.side_effect = remove_contact_from_list

        output = self.run_command(mock_client)

        self.assertEqual(mock_client.return_value.remove_contact_from_list.call_count, 3)
        self.inactive_user.refresh_from_db()
        self.assertEqual(self.inactive_user.brevo_contact_id, 3)
        self.assertIn(
            "Cleaning Brevo contact lists : List 10: 3 contacts, removing 2 not belonging to an active user", output
        )
        self.assertIn(
            "Cleaning Brevo contact lists : List 27: 2 contacts, removing 1 not belonging to an active user", output
        )
        self.assertIn("Cleaning Brevo contact lists : 1 errors", output)

    def test_does_nothing_without_active_users(self, mock_client):
        for user in [self.buyer, self.siae_user, self.user_with_new_email]:
            user.is_active = False
            user.save()

        output = self.run_command(mock_client)

        mock_client.return_value.get_contacts_from_list.assert_not_called()
        mock_client.return_value.remove_contact_from_list.assert_not_called()
        self.assertIn("No active user found", output)
