from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model
from django.db.models import Q


class EmailOrPhoneBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        UserModel = get_user_model()
        credential = username or kwargs.get(UserModel.USERNAME_FIELD) or kwargs.get("email") or kwargs.get("phone_number")

        if credential is None or password is None:
            return None

        try:
            user = UserModel.objects.get(
                Q(email__iexact=credential) | Q(phone_number=credential)
            )
        except (UserModel.DoesNotExist, UserModel.MultipleObjectsReturned):
            UserModel().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
