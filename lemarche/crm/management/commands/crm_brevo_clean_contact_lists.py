from django.conf import settings
from django.db.models import Q

from lemarche.users.models import User
from lemarche.utils.apis import api_brevo
from lemarche.utils.commands import BaseCommand


class Command(BaseCommand):
    """
    Remove from the Brevo contact lists filled with users (the buyer and SIAE signup lists) every email address
    that is not the current email of an active user: deleted or deactivated users, old addresses of users who
    changed their email, contacts added by hand...

    The contacts are only removed from the lists, not deleted from Brevo (their history and unsubscription status
    are kept). The users linked to a removed contact (same email, or same Brevo contact ID for users who changed
    their email) get their brevo_contact_id reset: otherwise create_contact would consider them as already in
    Brevo and never add them back to the list (e.g. a reactivated user, or the new email of a user).

    Usage:
    python manage.py crm_brevo_clean_contact_lists --dry-run
    python manage.py crm_brevo_clean_contact_lists
    python manage.py crm_brevo_clean_contact_lists --list-id=10 --list-id=27
    """

    help = "Remove from the Brevo signup lists the email addresses that are not the email of an active user"

    def add_arguments(self, parser):
        parser.add_argument(
            "--list-id",
            dest="list_ids",
            type=int,
            action="append",
            help="Brevo list ID to clean (can be repeated). Default: the buyer and SIAE signup lists",
        )
        parser.add_argument("--dry-run", dest="dry_run", action="store_true", help="Simulation mode (no changes)")

    def handle(self, list_ids=None, dry_run=False, **options):
        list_ids = list_ids or [settings.BREVO_CL_SIGNUP_BUYER_ID, settings.BREVO_CL_SIGNUP_SIAE_ID]
        self.stdout_info("-" * 80)
        self.stdout_info(f"Cleaning Brevo contact lists {list_ids}...")
        if dry_run:
            self.stdout_info("Simulation mode enabled - no changes will be made")

        active_user_emails = {
            email.lower() for email in User.objects.filter(is_active=True).values_list("email", flat=True)
        }
        if not active_user_emails:
            # safety net: never empty the lists because of an empty (e.g. misconfigured) database
            self.stdout_error("No active user found: stop here.")
            return
        self.stdout_info(f"Active users: {len(active_user_emails)}")

        brevo_client = api_brevo.BrevoContactsApiClient()
        stats = {"kept": 0, "removed": 0, "errors": 0}

        for list_id in list_ids:
            contacts = brevo_client.get_contacts_from_list(list_id=list_id)
            emails_to_remove = sorted(email for email in contacts if email and email.lower() not in active_user_emails)
            stats["kept"] += len(contacts) - len(emails_to_remove)
            self.stdout_info(
                f"List {list_id}: {len(contacts)} contacts, {len(emails_to_remove)} not belonging to an active user"
            )

            for email in emails_to_remove:
                if dry_run:
                    stats["removed"] += 1
                    continue
                try:
                    brevo_client.remove_contact_from_list(email, list_id)
                except api_brevo.BrevoApiError as e:
                    self.stdout_error(f"Failed to remove {email} from list {list_id}: {e}")
                    stats["errors"] += 1
                    continue
                # the user may have changed email since: also look for the Brevo contact ID
                User.objects.filter(
                    Q(email__iexact=email) | Q(brevo_contact_id=contacts[email]), brevo_contact_id__isnull=False
                ).update(brevo_contact_id=None)
                stats["removed"] += 1

        self.stdout_info("-" * 80)
        self.stdout_info("Cleaning completed! Results:")
        self.stdout_info(f"- Kept: {stats['kept']}")
        self.stdout_info(f"- {'To remove' if dry_run else 'Removed'}: {stats['removed']}")
        self.stdout_info(f"- Errors: {stats['errors']}")
