from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.views import APIView
from django.contrib.auth import authenticate
from .serializers import UserSerializer
from rest_framework.authtoken.models import Token
from django.contrib.auth import get_user_model

import logging
from .utils import send_otp_email
from .models import PasswordResetOTP




import csv
from django.http import HttpResponse
from rest_framework.permissions import IsAdminUser, IsAuthenticated, AllowAny
from django.contrib.auth import get_user_model

# PDF Imports
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet




logger = logging.getLogger(__name__)
User = get_user_model()

class RegisterAPI(generics.GenericAPIView):
    serializer_class = UserSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, created = Token.objects.get_or_create(user=user)
        return Response({
            "user": UserSerializer(user, context=self.get_serializer_context()).data,
            "token": token.key
        })

class LoginAPI(APIView):
    def post(self, request, *args, **kwargs):
        username = request.data.get("username")
        password = request.data.get("password")
        
        #Pass 'request=request' explicitly
        user = authenticate(request=request, username=username, password=password)
        
        if user is not None:
            token, created = Token.objects.get_or_create(user=user)
            return Response({
                "token": token.key,
                "username": user.username,
                "email": user.email,
                "phone_number": user.phone_number
            })
        
        return Response({"error": "Invalid Credentials"}, status=status.HTTP_400_BAD_REQUEST)

class LogoutAPI(APIView):
    def post(self, request, *args, **kwargs):
        try:
            request.user.auth_token.delete()
        except (AttributeError, Token.DoesNotExist):
            pass
        return Response(status=status.HTTP_204_NO_CONTENT)
    



class RequestPasswordResetOTPAPI(APIView):
    def post(self, request):
        email = request.data.get('email')
        if not email:
            return Response({"error": "Email is required"}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            user = User.objects.get(email=email)
            send_otp_email(user) # Generates and sends OTP
            return Response({"message": "OTP sent to your email."}, status=status.HTTP_200_OK)
        except User.DoesNotExist:
            # Security: Don't reveal if email exists or not, just say sent
            return Response({"message": "If an account exists, an OTP has been sent."}, status=status.HTTP_200_OK)

class ResetPasswordWithOTPAPI(APIView):
    def post(self, request):
        email = request.data.get('email')
        otp_input = request.data.get('otp')
        new_password = request.data.get('new_password')

        if not email or not otp_input or not new_password:
            return Response({"error": "Missing fields"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(email=email)
            
            # Find the OTP in DB
            otp_obj = PasswordResetOTP.objects.filter(user=user, otp_code=otp_input).last()

            if otp_obj and otp_obj.is_valid():
                # Success! Change Password
                user.set_password(new_password)
                user.save()
                
                # Delete used OTP
                otp_obj.delete()
                
                return Response({"message": "Password changed successfully. You can now login."}, status=status.HTTP_200_OK)
            else:
                return Response({"error": "Invalid or expired OTP."}, status=status.HTTP_400_BAD_REQUEST)
                
        except User.DoesNotExist:
            return Response({"error": "User not found"}, status=status.HTTP_400_BAD_REQUEST)


class DownloadUserCSVAPI(APIView):

    def get(self, request):
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="users_data.csv"'

        writer = csv.writer(response)
        # Write Header
        writer.writerow(['ID', 'Username', 'Email', 'Phone Number', 'First Name', 'Last Name', 'Date Joined'])

        # Write Data (Using iterator for memory efficiency with 10k users)
        users = User.objects.all().iterator()
        
        for user in users:
            writer.writerow([
                user.id, 
                user.username, 
                user.email, 
                user.phone_number, 
                user.first_name, 
                user.last_name,
                user.date_joined.strftime("%Y-%m-%d %H:%M:%S")
            ])

        return response

class DownloadUserPDFAPI(APIView):
    permission_classes = [AllowAny]
    def get(self, request):
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = 'attachment; filename="all_users.pdf"'
        doc = SimpleDocTemplate(response, pagesize=landscape(letter))
        elements = []
        
        # Title
        styles = getSampleStyleSheet()
        elements.append(Paragraph("Registered users", styles['Title']))
        # Table Header
        data = [['ID', 'Username', 'Email', 'Phone', 'Joined']]
        users = User.objects.all().order_by('-date_joined') 

        for user in users:
            data.append([
                str(user.id),
                user.username[:15], # Truncate long text
                user.email[:25],
                user.phone_number or "N/A",
                user.date_joined.strftime("%Y-%m-%d")
            ])

        # Create Table
        table = Table(data, colWidths=[40, 120, 180, 100, 100])

        # Add Styling (Borders, Colors)
        style = TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
            ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ])
        table.setStyle(style)

        elements.append(table)
        doc.build(elements)
        
        return response
    
class BulkUploadUsersAPI(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        print("I got in")
        print("=== START: Bulk user upload request ===")
        
        try:
            file = request.FILES.get('file')
            print(f"File received: {file.name if file else 'None'}")
            
            if not file:
                return Response({"error": "No file uploaded"}, status=status.HTTP_400_BAD_REQUEST)
            
            print(f"File size: {file.size} bytes")
            print("Starting to read file...")
            
            decoded_file = file.read().decode('utf-8').splitlines()
            print(f"File decoded successfully. Total lines: {len(decoded_file)}")
            
            reader = csv.reader(decoded_file)
            next(reader, None)
            
            # First pass: collect all data and validate
            rows_data = []
            errors = []
            
            print("Validating rows...")
            for idx, row in enumerate(reader, start=1):
                try:
                    email = row[0].strip()
                    username = row[1].strip()
                    phone_number = row[2].strip() if len(row) > 2 else None
                    password = row[3].strip()
                    
                    if not email or not username or not password:
                        errors.append(f"Row {idx}: Missing required fields.")
                        continue
                    
                    rows_data.append({
                        'email': email,
                        'username': username,
                        'phone_number': phone_number,
                        'password': password,
                        'row_num': idx
                    })
                    
                except IndexError:
                    errors.append(f"Row {idx}: Invalid column count.")
                    continue
            
            print(f"Validated {len(rows_data)} rows")
            
            # Check existing emails in ONE query
            emails = [r['email'] for r in rows_data]
            existing_emails = set(User.objects.filter(email__in=emails).values_list('email', flat=True))
            print(f"Found {len(existing_emails)} existing emails")
            
            # Filter out existing emails
            users_to_create = []
            created_usernames = []
            
            for data in rows_data:
                if data['email'] in existing_emails:
                    errors.append(f"Row {data['row_num']}: Email {data['email']} already exists.")
                    continue
                
                user = User(
                    email=data['email'],
                    username=data['username'],
                    phone_number=data['phone_number']
                )
                user.set_password(data['password'])
                users_to_create.append(user)
                created_usernames.append(data['username'])
            
                print(f"Creating {len(users_to_create)} users...")

                # Bulk create in batches of 1000
                if users_to_create:
                    batch_size = 1000
                    for i in range(0, len(users_to_create), batch_size):
                        batch = users_to_create[i:i + batch_size]
                        User.objects.bulk_create(batch)
                        print(f"Created batch {i//batch_size + 1} ({len(batch)} users)")
                            
                        return Response(
                            {
                                "created_users": created_usernames,
                                "errors": errors
                            },
                status=status.HTTP_201_CREATED
            )
            
        except Exception as e:
            print(f"=== ERROR: {str(e)} ===")
            import traceback
            traceback.print_exc()
            return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)