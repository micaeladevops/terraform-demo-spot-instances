import boto3
import os
import json
import logging
from datetime import datetime, timedelta

asg_client = boto3.client('autoscaling')
dynamodb = boto3.resource('dynamodb')
logger = logging.getLogger()
logger.setLevel(logging.INFO)

table = dynamodb.Table(os.environ['DYNAMODB_TABLE'])
ASG_NAME = os.environ['ASG_NAME']
BASE_WAIT_MINUTES = int(os.environ.get('BASE_WAIT_MINUTES', '10'))


def get_wait_minutes(warning_count):
    """
    Cool down exponencial: cada interrupcion duplica el tiempo de espera.
    Ejemplo: 1 interrupcion = 10 min, 2 = 20 min, 3 = 40 min, max 120 min.
    Esto evita el flapping si una pool esta bajo presion sostenida.
    """
    wait = BASE_WAIT_MINUTES * (2 ** (warning_count - 1))
    return min(wait, 120)  # cap en 120 minutos


def get_current_spot_percentage(asg_name):
    """
    Consulta el ASG para saber el porcentaje actual de Spot.
    """
    try:
        response = asg_client.describe_auto_scaling_groups(
            AutoScalingGroupNames=[asg_name]
        )
        if response['AutoScalingGroups']:
            asg = response['AutoScalingGroups'][0]
            policy = asg.get('MixedInstancesPolicy', {})
            distribution = policy.get('InstancesDistribution', {})
            on_demand_pct = distribution.get('OnDemandPercentageAboveBaseCapacity', 100)
            return 100 - on_demand_pct  # retorna % Spot
    except Exception as e:
        logger.error(f"Error consultando ASG: {e}")
    return None


def restore_spot_instances(asg_name, spot_percentage=80):
    """
    Restaura el mix original de Spot/On-Demand en el ASG.
    """
    on_demand_pct = 100 - spot_percentage
    asg_client.update_auto_scaling_group(
        AutoScalingGroupName=asg_name,
        MixedInstancesPolicy={
            'InstancesDistribution': {
                'OnDemandPercentageAboveBaseCapacity': on_demand_pct
            }
        }
    )
    logger.info(f"ASG {asg_name} restaurado a {spot_percentage}% Spot / {on_demand_pct}% On-Demand")


def lambda_handler(event, context):
    try:
        response = table.get_item(Key={'Id': 'spot_instance_warning'})

        if 'Item' not in response:
            logger.info("No hay warnings previos en DynamoDB. Nada que restaurar.")
            return {'statusCode': 200, 'body': 'No warnings found'}

        item = response['Item']
        last_warning = item['LastWarningReceived']
        warning_count = int(item.get('WarningCount', 1))
        last_warning_time = datetime.fromisoformat(last_warning)

        # Calcula el tiempo de espera con cool down exponencial
        wait_minutes = get_wait_minutes(warning_count)
        elapsed = datetime.now() - last_warning_time
        remaining = timedelta(minutes=wait_minutes) - elapsed

        logger.info(f"Ultimo warning: {last_warning}")
        logger.info(f"Warning count: {warning_count}")
        logger.info(f"Tiempo de espera configurado: {wait_minutes} minutos")
        logger.info(f"Tiempo transcurrido: {elapsed}")

        if elapsed < timedelta(minutes=wait_minutes):
            logger.info(f"Aun en cooldown. Faltan {remaining} para restaurar Spot.")
            return {
                'statusCode': 200,
                'body': json.dumps({
                    'status': 'cooldown',
                    'wait_minutes': wait_minutes,
                    'remaining': str(remaining)
                })
            }

        # Verificar si el ASG ya esta en modo On-Demand (si no, no hay nada que hacer)
        current_spot_pct = get_current_spot_percentage(ASG_NAME)
        if current_spot_pct is None:
            logger.error("No se pudo obtener el estado actual del ASG")
            return {'statusCode': 500, 'body': 'Could not get ASG state'}

        if current_spot_pct >= 80:
            logger.info(f"El ASG ya tiene {current_spot_pct}% Spot. No necesita restauracion.")
            return {'statusCode': 200, 'body': 'Already at optimal Spot percentage'}

        # Restaurar el mix original
        logger.info(f"Cooldown terminado. Restaurando 80% Spot en ASG {ASG_NAME}...")
        restore_spot_instances(ASG_NAME, spot_percentage=80)

        # Resetear el contador de warnings en DynamoDB
        table.update_item(
            Key={'Id': 'spot_instance_warning'},
            UpdateExpression='SET WarningCount = :val',
            ExpressionAttributeValues={':val': 0}
        )

        return {
            'statusCode': 200,
            'body': json.dumps({
                'status': 'restored',
                'spot_percentage': 80,
                'wait_minutes_used': wait_minutes
            })
        }

    except Exception as e:
        logger.error(f"Error: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'body': str(e)
        }
