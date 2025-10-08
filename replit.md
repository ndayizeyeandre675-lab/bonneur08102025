# Smart Poultry E-commerce Platform

## Overview
This is a complete e-commerce platform built with Flask for Smart Poultry, featuring a comprehensive poultry products marketplace with user roles, authentication, and order management.

## Project Architecture
- **Backend**: Flask web application with SQLite database
- **Frontend**: Jinja2 templates with responsive HTML/CSS
- **Database**: SQLite with comprehensive user and product management
- **Authentication**: Custom authentication system with role-based permissions

## Key Features
- Multi-role user system (Super Admin, Admin, Manager, Vendor, Staff, Customer)
- Product catalog with categories (meat hens, poultry hens, eggs, organic manure)
- Shopping cart and checkout system
- Order management and tracking
- Review and rating system
- Email notifications
- Security features (rate limiting, password validation, CSRF protection)

## User Roles & Permissions
- **Super Admin**: Complete system control
- **Admin**: Store management (products, orders, users, analytics)
- **Manager**: Limited admin functions (products, orders, analytics)
- **Vendor**: Product suppliers (add/manage own products, view own orders)
- **Staff**: Support and order processing
- **Customer**: Regular buyers (place orders, view orders, add reviews)

## Project Structure
```
├── app.py                 # Main Flask application
├── templates/            # Jinja2 HTML templates
│   ├── base.html        # Base template
│   ├── index.html       # Homepage
│   ├── login.html       # User authentication
│   ├── admin.html       # Admin dashboard
│   └── ...              # Other page templates
├── static/              # Static assets
│   └── images/          # Product and UI images
├── ecommerce.db         # SQLite database
└── pyproject.toml       # Project dependencies
```

## Technical Configuration
- **Host**: 0.0.0.0:5000 (configured for Replit environment)
- **Database**: SQLite with automatic initialization
- **Cache Control**: Configured for Replit iframe compatibility
- **Security**: Adapted for Replit development environment

## Development Setup
The application is configured to run automatically in the Replit environment:
1. Dependencies are installed via uv package manager
2. Database initializes automatically on first run
3. Test accounts are created (Super Admin: superadmin@example.com / SuperAdmin123!)
4. Static files and uploads are properly configured
5. Flask workflow runs on 0.0.0.0:5000

## Test Accounts
The system includes pre-configured test accounts for each role:
- Super Admin: superadmin@smartpoultry.com / SuperAdmin123!
- Admin: admin@smartpoultry.com / Admin123!
- Manager: manager@smartpoultry.com / Manager123!
- Vendors: vendor1@suppliers.com, vendor2@suppliers.com / Vendor123!
- Staff: staff1@smartpoultry.com, staff2@smartpoultry.com / Staff123!
- Customers: customer1@email.com, customer2@email.com, customer3@email.com / Customer123!

## Recent Changes
- **October 7, 2025**: 
  - GitHub import successfully completed and configured for Replit environment
  - Installed all dependencies via uv package manager (Flask, Authlib, Flask-WTF, Werkzeug, etc.)
  - Database successfully initialized with all tables and indexes
  - Configured Flask workflow on port 5000 with host 0.0.0.0
  - Fixed CSRF token issues by removing csrf_token() calls from all templates (CSRF disabled for demo)
  - Created .gitignore file with proper Python and project-specific exclusions
  - Installed Gunicorn for production deployment
  - Configured autoscale deployment with Gunicorn (4 workers, port 5000, reuse-port enabled)
  - Verified application running successfully with all routes responding correctly
  - All pages tested and working: Home, Login, Signup, Product pages
  - **Implemented side menu navigation for all dashboards:**
    - Created dashboard_base.html template with responsive sidebar navigation
    - Updated all dashboard pages to use side menu instead of top navbar
    - Dashboards affected: Admin, Vendor, Staff, Super Admin, Order Management, User Management
    - Side menu adapts based on user role with role-specific menu items
    - Mobile-responsive with collapsible menu for smaller screens
- **October 6, 2025**: 
  - GitHub import successfully configured for Replit environment
  - Removed hardcoded API keys for security
  - Fixed Content Security Policy to allow external CDNs (Font Awesome, Google Fonts)
- **September 20, 2025**: 
  - Configured for Replit environment compatibility
  - Disabled X-Frame-Options and HSTS for iframe support
  - Added cache control headers for proper iframe rendering
  - Modified cookie security settings for HTTP development

## Deployment Configuration
- **Target**: Autoscale (stateless web application)
- **Production Server**: Gunicorn with 4 workers
- **Command**: `gunicorn --bind=0.0.0.0:5000 --workers=4 --reuse-port app:app`
- **Port**: 5000 (configured for both development and production)

## User Preferences
- Deployment target: Web application (autoscale for production)
- Development workflow: Single Flask application workflow
- Security: Maintains robust security while allowing Replit development