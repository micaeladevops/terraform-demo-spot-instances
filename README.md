# Spot Instance Demo - Terraform

Infraestructura completa para la charla "Sobreviviendo a la factura de AWS: Estrategias para usar Spot Instances sin interrupciones".

## Arquitectura

```
EventBridge (Spot Warning / Rebalance Recommendation)
    ↓
SNS Topic
    ↓
Lambda 1 (Interruption Handler)
    ├── Registra en DynamoDB
    ├── Modifica ASG → 100% On-Demand
    ├── Drena la instancia Spot (DRAINING)
    └── Espera nueva instancia On-Demand lista
    
EventBridge Scheduler (cada 5 min)
    ↓
Lambda 2 (Restorer)
    ├── Lee DynamoDB
    ├── Calcula cooldown exponencial
    └── Restaura ASG → 80% Spot / 20% On-Demand
```

## Mejoras respecto a los artículos originales

| Feature | Artículos | Esta versión |
|---------|-----------|--------------|
| Spot allocation strategy | capacity-optimized | price-capacity-optimized |
| Capacity Rebalancing | No | Sí |
| Orden de reemplazo | Matar Spot → Levantar OD | Levantar OD → Drenar Spot |
| Restauración | Timer fijo 10 min | Cool down exponencial |
| Rebalance Recommendation | No | Sí (EventBridge) |

## Uso

### Deploy
```bash
terraform init
terraform plan
terraform apply
```

### Destroy (para no gastar créditos)
```bash
terraform destroy
```

### Simular un Spot interruption warning (demo)
```bash
# Ver el comando en los outputs
terraform output test_command

# O directamente:
aws events put-events --entries '[{
  "Source": "custom.testing",
  "DetailType": "EC2 Spot Instance Interruption Warning",
  "Detail": "{\"instance-id\": \"i-XXXXXXXXXX\", \"instance-action\": \"terminate\"}",
  "Resources": []
}]' --region us-east-1
```

### Ver logs del Lambda en tiempo real
```bash
aws logs tail /aws/lambda/spot-demo-interruption-handler --follow --region us-east-1
```

## Variables

| Variable | Default | Descripción |
|----------|---------|-------------|
| aws_region | us-east-1 | Región AWS |
| project_name | spot-demo | Prefijo para todos los recursos |
| on_demand_percentage | 20 | % On-Demand en el ASG |
| spot_restore_minutes | 10 | Minutos base para restaurar Spot |

## Costo estimado (us-east-1)

| Recurso | Costo/hora |
|---------|------------|
| t3.medium On-Demand | $0.0416 |
| t3.medium Spot | ~$0.015 |
| NAT Gateway | $0.045 |
| Lambda | Prácticamente $0 |
| DynamoDB | Prácticamente $0 |

**Con 2 instancias en 80% Spot:** ~$0.07/hora vs $0.083/hora On-Demand puro.

> ⚠️ Recordá hacer `terraform destroy` cuando termines la demo para no acumular costos.
