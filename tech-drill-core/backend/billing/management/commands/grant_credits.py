from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from billing.services import get_balance_summary, grant_admin_credits


class Command(BaseCommand):
    help = 'Add (or remove with a negative amount) purchased-bucket AI credits for a user.'

    def add_arguments(self, parser):
        parser.add_argument('email', help='Email address of the user')
        parser.add_argument(
            'amount', type=int, help='Credits to add. Use a negative value to remove.'
        )
        parser.add_argument('--reason', default='', help='Note stored in the ledger entry')
        parser.add_argument(
            '--reference',
            default=None,
            help='Idempotency key. Re-running with the same reference does nothing.',
        )

    def handle(self, *args, **options):
        amount = options['amount']
        if amount == 0:
            raise CommandError('amount must not be zero')

        User = get_user_model()
        try:
            user = User.objects.get(email__iexact=options['email'].strip())
        except User.DoesNotExist as exc:
            raise CommandError(f'User not found: {options["email"]}') from exc

        before = get_balance_summary(user)['total']
        result = grant_admin_credits(
            user, amount=amount, reason=options['reason'], reference=options['reference']
        )
        after = get_balance_summary(user)['total']

        if not result.created:
            self.stdout.write(
                self.style.WARNING(
                    f'Already applied (reference={options["reference"]}). '
                    f'Balance unchanged: {after:,}'
                )
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f'{user.email}: {amount:+,} credits (balance {before:,} -> {after:,}, '
                f'ledger entry #{result.entry.pk})'
            )
        )
