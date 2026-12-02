from allauth.account.adapter import DefaultAccountAdapter
from django.urls import reverse, reverse_lazy

from lemarche.users.models import User
from lemarche.utils.apis import api_brevo
from lemarche.utils.emails import add_to_contact_list
from lemarche.utils.urls import get_safe_url
from lemarche.www.auth.tasks import notify_team_new_user


class LeMarcheAccountAdapter(DefaultAccountAdapter):
    def get_login_redirect_url(self, request):
        """
        This redirect is called only if the user already has a verifier email.
        If not, upon login the user will be redirected the the page asking to check its email.
        This method could work out of the box with the CustomLoginView and overridden get_success_url()
        """
        success_url = super().get_login_redirect_url(request)
        next_url = self.request.GET.get("next", None)
        # sanitize next_url
        if next_url:
            safe_url = get_safe_url(self.request, param_name="next")
            if safe_url:
                return safe_url
        elif self.request.user.kind == User.KIND_SIAE:
            return reverse_lazy("dashboard:home")
        elif self.request.user.kind == User.KIND_BUYER:
            return reverse_lazy("siae:search_results")
        return success_url

    def get_signup_redirect_url(self, request):
        success_url = super().get_signup_redirect_url(request)

        # allauth computes the signup redirect when the login completes, i.e. with mandatory email verification
        # in the email confirmation request (the signup form data is no longer available): the user is logged in.
        if self.request.user.kind == User.KIND_BUYER:
            success_url = reverse_lazy("siae:search_results") + "?show_invite_colleagues_modal=true"
        next_url = self.request.GET.get("next", None)
        # sanitize next_url
        if next_url:
            safe_url = get_safe_url(self.request, param_name="next")
            if safe_url:
                return safe_url
        elif self.request.user.kind == User.KIND_SIAE:
            return reverse_lazy("dashboard:home")

        return success_url

    def send_account_already_exists_mail(self, email):
        """
        Sent instead of creating an account when signing up with an address that already has one
        (enumeration prevention): link to le-marche's password reset page rather than allauth's.
        """
        context = {
            "email": email,
            "password_reset_url": self.request.build_absolute_uri(reverse("auth:password_reset")),
            "login_url": self.request.build_absolute_uri(reverse("account_login")),
        }
        self.send_mail("account/email/account_already_exists", email, context)

    def save_user(self, request, user, form, commit=True):
        """
        Add extra data from the form to 'extra_data' JSON field
        """
        user = super().save_user(request, user, form, commit=False)

        # Hard to understand allauth logic, this code could also be in in the .save() method of the SignUpForm
        # But it may be better to regroup all the logic here, it would be as ugly in .save()
        user.kind = form.cleaned_data.get("kind")
        user.first_name = form.cleaned_data.get("first_name")
        user.last_name = form.cleaned_data.get("last_name")
        user.phone = form.cleaned_data.get("phone")
        user.buyer_kind_detail = form.cleaned_data.get("buyer_kind_detail")
        user.company_name = form.cleaned_data.get("company_name")
        user.position = form.cleaned_data.get("position")
        user.partner_kind = form.cleaned_data.get("partner_kind")
        user.accept_rgpd = form.cleaned_data.get("accept_rgpd")

        if commit:
            user.save()
            user.sectors.set(form.cleaned_data.get("sectors"))
            # signup notification email and slack notification for the team
            notify_team_new_user(user)
            # the user is added to Brevo once the email address is confirmed (see confirm_email)

        return user

    def confirm_email(self, request, email_address):
        """
        Add the user to Brevo (to send the welcome email + automation) only once the address is confirmed:
        anyone can sign up with an address that is not theirs, Brevo must not email it.
        """
        confirmed = super().confirm_email(request, email_address)
        user = email_address.user
        if confirmed and email_address.verified and email_address.email.lower() == user.email.lower():
            try:
                add_to_contact_list(user, "signup")
            except api_brevo.BrevoApiError:
                # Log the error but do not raise it, as this is not critical for the email confirmation
                # no need to add more logging here, as the BrevoApiError is already logged in add_to_contact_list
                pass
        return confirmed
