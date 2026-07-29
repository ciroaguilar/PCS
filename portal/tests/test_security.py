from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from portal.models import CloudService, Customer, UserProfile
from portal.services.excel import safe_excel_value

class PortalSecurityTests(TestCase):
    def setUp(self):
        self.customer_a = Customer.objects.create(ruc="20100000001", business_name="Cliente A")
        self.customer_b = Customer.objects.create(ruc="20100000002", business_name="Cliente B")

    def create_user(self, username, role, customer=None):
        user = User.objects.create_user(username=username, password="ClaveSegura!12345")
        profile = user.profile
        profile.role = role
        profile.customer = customer
        profile.save()
        return user

    def test_customer_search_never_lists_by_default(self):
        user = self.create_user("operador", UserProfile.Role.OPERATOR)
        self.client.force_login(user)
        response = self.client.get(reverse("customer_search"))
        self.assertNotContains(response, "Cliente A")
        self.assertNotContains(response, "Cliente B")

    def test_client_cannot_access_another_ruc(self):
        user = self.create_user("cliente", UserProfile.Role.CLIENT, self.customer_a)
        self.client.force_login(user)
        response = self.client.get(reverse("customer_detail", args=[self.customer_b.ruc]))
        self.assertEqual(response.status_code, 403)

    def test_agent_requires_exact_search_before_detail(self):
        user = self.create_user("agente", UserProfile.Role.AGENT)
        self.client.force_login(user)
        direct = self.client.get(reverse("customer_detail", args=[self.customer_a.ruc]))
        self.assertEqual(direct.status_code, 403)
        searched = self.client.get(reverse("customer_search"), {"buscar": "1", "ruc": self.customer_a.ruc})
        self.assertEqual(searched.status_code, 200)
        allowed = self.client.get(reverse("customer_detail", args=[self.customer_a.ruc]))
        self.assertEqual(allowed.status_code, 200)

    def test_excel_formula_injection_is_escaped(self):
        self.assertEqual(safe_excel_value("=HYPERLINK(\"x\")"), "'=HYPERLINK(\"x\")")

    def test_service_unique_rule(self):
        CloudService.objects.create(customer=self.customer_a, cloud_provider="AZURE", product_code="373752", concept_code="7164", subscription_name="Default")
        duplicate = CloudService(customer=self.customer_a, cloud_provider="AZURE", product_code="373752", concept_code="7164", subscription_name="default")
        with self.assertRaises(Exception):
            duplicate.full_clean()
