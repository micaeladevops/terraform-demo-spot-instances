import boto3
import os
import json
import logging
from datetime import datetime, timedelta

# Clientes
as_client = boto3.client('autoscaling')
ec2_client = boto3.client('ec2') # Nuevo cliente para el Score
dynamodb = boto3.resource('dynamodb')

logger = logging.getLogger()
logger.setLevel(logging.INFO)

table = dynamodb.Table(os.environ['DYNAMODB_TABLE'])
ASG_NAME = os.environ['ASG_NAME']
WAIT_MINUTES = 10 # Timer de silencio fijo para la demo
MIN_SCORE = 7     # Score mínimo de confianza

def get_spot_score():
    """
    Consulta el Spot Placement Score de AWS.
    Retorna el puntaje (1-10) para el tipo de instancia principal.
    """
    try:
        # En una arquitectura real, leeríamos los tipos del ASG. 
        # Para la demo, consultamos t3.medium.
        response = ec2_client.get_spot_placement_scores(
            InstanceTypes=['t3.medium'],
            TargetCapacity=1,
            RegionNames=['us-east-1'],
            SingleAvailabilityZone=False
        )
        score = response['SpotPlacementScores'][0]['Score']
        logger.info(f"Spot Placement Score actual: {score}")
        return score
    except Exception as e:
        logger.error(f"Error consultando Spot Score: {e}")
        return 0

def restore_spot_instances(asg_name, spot_percentage=80):
    on_demand_pct = 100 - spot_percentage
    as_client.update_auto_scaling_group(
        AutoScalingGroupName=asg_name,
        MixedInstancesPolicy={
            'InstancesDistribution': {
                'OnDemandPercentageAboveBaseCapacity': on_demand_pct
            }
        }
    )
    logger.info(f"ASG {asg_name} restaurado a {spot_percentage}% Spot.")

def lambda_handler(event, context):
    try:
        response = table.get_item(Key={'Id': 'spot_instance_warning'})
        
        if 'Item' not in response:
            return {'statusCode': 200, 'body': 'Sin warnings registrados.'}

        item = response['Item']
        last_warning_time = datetime.fromisoformat(item['LastWarningReceived'])
        elapsed = datetime.now() - last_warning_time

        # 1. VALIDACIÓN DE SILENCIO (Los 10 minutos)
        if elapsed < timedelta(minutes=WAIT_MINUTES):
            faltan = timedelta(minutes=WAIT_MINUTES) - elapsed
            logger.info(f"Aún en zona de turbulencia. Faltan {faltan.seconds // 60} min.")
            return {'statusCode': 200, 'body': 'Cooldown de tiempo activo.'}

        # 2. VALIDACIÓN DE MERCADO (Spot Placement Score)
        score = get_spot_score()
        if score < MIN_SCORE:
            logger.info(f"Pasaron 10 min, pero el Score es {score}. Riesgo alto, no restauro.")
            return {'statusCode': 200, 'body': 'Score insuficiente.'}

        # 3. ACCIÓN
        logger.info("Doble validación exitosa (Silencio + Score). Restaurando...")
        restore_spot_instances(ASG_NAME)
        
        # Opcional: Podés borrar el item de Dynamo o resetearlo
        table.delete_item(Key={'Id': 'spot_instance_warning'})

        return {'statusCode': 200, 'body': 'Mix Spot restaurado con éxito.'}

    except Exception as e:
        logger.error(f"Error: {str(e)}", exc_info=True)
        return {'statusCode': 500, 'body': str(e)}