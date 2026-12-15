from django.contrib.auth.backends import ModelBackend
from django.contrib.auth import get_user_model

from .utils import normalize_phone


class UsernameOrPhoneBackend(ModelBackend):
    """
    يسمح بتسجيل الدخول باسم المستخدم أو رقم الهاتف.
    مفيد لأولياء الأمور الذين ينسون اسم المستخدم لكن يتذكرون رقمهم.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        UserModel = get_user_model()
        if username is None:
            username = kwargs.get(UserModel.USERNAME_FIELD)
        if not username or password is None:
            return None

        username = username.strip()
        user = UserModel._default_manager.filter(username=username).first()
        if user is None:
            phone = normalize_phone(username)
            if phone:
                user = UserModel._default_manager.filter(phone=phone).first()

        if user is None:
            # نفس زمن التنفيذ تقريباً لتقليل كشف وجود الحساب
            UserModel().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
