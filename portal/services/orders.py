from portal.models import CloudService


def sync_service_from_order(order):
    product_code, concept_code = CloudService.PROVIDER_PRODUCT_MAP[order.cloud_service]
    subscription = order.subscription_name.strip() or f"PEDIDO-{order.pk}"
    service = order.generated_services.filter(is_active=True).first()
    if not service:
        service = CloudService.objects.filter(
            customer=order.customer,
            product_code=product_code,
            subscription_name__iexact=subscription,
        ).first()
    created = service is None
    if created:
        service = CloudService(customer=order.customer)
    service.order = order
    service.cloud_provider = order.cloud_service
    service.wholesaler = order.wholesaler
    service.cloud_service_type = order.cloud_service_type
    service.product_code = product_code
    service.concept_code = concept_code
    service.subscription_name = subscription
    service.service_description = order.contracted_service
    service.per_code = order.per_code
    service.payg_cost_pvp = order.payg_cost_pvp
    service.payg_price_pvp = order.payg_price_pvp
    service.ri1y_cost_pvp = order.ri1y_cost_pvp
    service.ri1y_price_pvp = order.ri1y_price_pvp
    service.ri3y_cost_pvp = order.ri3y_cost_pvp
    service.ri3y_price_pvp = order.ri3y_price_pvp
    service.marketplace_cost_pvp = order.marketplace_cost_pvp
    service.marketplace_price_pvp = order.marketplace_price_pvp
    service.record_status = service.record_status or "Pendiente de completar"
    service.is_active = True
    service.deactivated_at = None
    service.full_clean()
    service.save()
    return service, created
