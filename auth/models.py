# auth/models.py
from pydantic import BaseModel, EmailStr
from typing import Optional

class RegisterRequest(BaseModel):
    username: str
    email:    str
    password: str
    terms_accepted: bool

class LoginRequest(BaseModel):
    email:    str
    password: str

## UPDATE USERNAME
class UpdateUsernameRequest(BaseModel):
    username: str
    password: str

## SEND EMAIL CODE VERIFICATION
class VerifyEmailRequest(BaseModel):
    email: str
    code:  str

## REENVIO DO CODE CASO NAO RECEBA O PRIMEIRO
class ResendCodeRequest(BaseModel):
    email: str
    code:  str

## CODE VERIFICATION PASSWORD FORGOT
class VerifyResetCodeRequest(BaseModel):
    email: EmailStr
    code: str

## CHANGE PASSWORD
class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

# FORGOT PASSWORD REQUEST
class ForgotPasswordRequest(BaseModel):
    email: str

class ResetPasswordRequest(BaseModel):
    email: str
    code: str
    new_password: str

## USER PREFERENCES
class UpdatePreferencesRequest(BaseModel):
    notifications_enabled: Optional[bool] = None
    theme: Optional[str] = None

#DELETE ACCOUNT
class DeleteAccountRequest(BaseModel):
    password: str
