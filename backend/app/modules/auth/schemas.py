from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)


class ResendVerificationRequest(BaseModel):
    email: EmailStr


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    password: str = Field(min_length=8, max_length=128)


class OnboardingRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=128)
    username: str = Field(min_length=3, max_length=30)
    new_password: str = Field(min_length=8, max_length=128)
    timezone: str = Field(min_length=1, max_length=64)
    avatar_id: str | None = None


class ProfileUpdateRequest(BaseModel):
    # Display alias shown instead of the username when set.
    display_name: str | None = Field(default=None, max_length=40)
    username: str | None = Field(default=None, min_length=3, max_length=30)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    # Catalog avatar id; empty string clears the picture.
    avatar_id: str | None = None
    # Phone-uploaded photo as a resized data URL; empty string clears it.
    avatar_image_data_url: str | None = Field(default=None, max_length=400000)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)
