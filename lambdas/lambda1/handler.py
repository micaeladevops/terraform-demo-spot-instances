from __future__ import print_function
import boto3
import json
import logging
from datetime import datetime
import os
import time

dynamodb = boto3.resource('dynamodb')
client_ASG = boto3.client('autoscaling')
client_ECS = boto3.client('ecs')
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger()
table = dynamodb.Table(os.environ['DYNAMODB_TABLE'])
CLUSTER_NAME = os.environ['ECS_CLUSTER_NAME']


def get_asg_name(instance_id):
    try:
        response = client_ASG.describe_auto_scaling_instances(
            InstanceIds=[instance_id]
        )
        if response['AutoScalingInstances']:
            return response['AutoScalingInstances'][0]['AutoScalingGroupName']
        return None
    except Exception as e:
        logger.error(f"Error getting ASG name for instance {instance_id}: {e}")
        return None


def wait_for_new_ondemand_instance(timeout=300):
    """
    Espera hasta que haya al menos un Container Instance On-Demand ACTIVE en el cluster.
    Esto garantiza que hay capacidad antes de drenar la Spot.
    """
    logger.info("Esperando nueva instancia On-Demand en el cluster ECS...")
    ec2_client = boto3.client('ec2')
    start_time = time.time()

    while time.time() - start_time < timeout:
        try:
            response = client_ECS.list_container_instances(
                cluster=CLUSTER_NAME,
                status='ACTIVE'
            )

            if response['containerInstanceArns']:
                details = client_ECS.describe_container_instances(
                    cluster=CLUSTER_NAME,
                    containerInstances=response['containerInstanceArns']
                )

                for instance in details['containerInstances']:
                    ec2_id = instance['ec2InstanceId']
                    ec2_details = ec2_client.describe_instances(InstanceIds=[ec2_id])
                    lifecycle = ec2_details['Reservations'][0]['Instances'][0].get(
                        'InstanceLifecycle', 'on-demand'
                    )

                    if lifecycle != 'spot':
                        logger.info(f"Instancia On-Demand {ec2_id} lista en el cluster!")
                        return True

        except Exception as e:
            logger.error(f"Error verificando instancias: {e}")

        logger.info("Sin instancia On-Demand lista aun, reintentando en 15s...")
        time.sleep(15)

    logger.warning(f"Timeout ({timeout}s) esperando instancia On-Demand. Procediendo igual.")
    return False


def drain_spot_instance(instance_id):
    """
    Pone la Container Instance en estado DRAINING.
    ECS migra las tasks a otros nodos ordenadamente antes de que el EC2 muera.
    """
    try:
        response = client_ECS.list_container_instances(
            cluster=CLUSTER_NAME,
            filter=f'ec2InstanceId == {instance_id}'
        )

        if response['containerInstanceArns']:
            container_instance_arn = response['containerInstanceArns'][0]
            client_ECS.update_container_instances_state(
                cluster=CLUSTER_NAME,
                containerInstances=[container_instance_arn],
                status='DRAINING'
            )
            logger.info(f"Container instance {container_instance_arn} en estado DRAINING")
            return True
        else:
            logger.warning(f"No se encontro container instance para EC2 {instance_id}")
    except Exception as e:
        logger.error(f"Error draining instance {instance_id}: {e}")
    return False


def lambda_handler(event, context):
    try:
        logger.debug("Full event: %s", json.dumps(event))
        
        # Detectar si el evento viene de SNS o es directo de EventBridge/Test
        if 'Records' in event:
            line = event['Records'][0]['Sns']['Message']
            if isinstance(line, str):
                message = json.loads(line)
            else:
                message = line
        else:
            # Si no hay Records, asumimos que es el mensaje directo (útil para pruebas)
            message = event

        logger.debug("Parsed message: %s", json.dumps(message))

        instance_id = None
        if 'detail' in message and 'instance-id' in message['detail']:
            instance_id = message['detail']['instance-id']
        elif 'instance-id' in message:
            instance_id = message['instance-id']
        elif 'instance_id' in message:
            instance_id = message['instance_id']
        elif 'instanceId' in message:
            instance_id = message['instanceId']

        if not instance_id:
            logger.error("No se encontro instance-id en el mensaje. Message: %s", json.dumps(message))
            return {
                'statusCode': 400,
                'body': 'Error: instance-id es requerido en el mensaje'
            }

        logger.info(f"Warning recibido para instancia: {instance_id}")

        asg_name = get_asg_name(instance_id)
        if not asg_name:
            logger.error("No se encontro ASG para la instancia")
            return {'statusCode': 400, 'body': 'No ASG found for instance'}

        # Paso 1: Registrar el evento en DynamoDB
        timestamp = datetime.now().isoformat()
        table.put_item(
            Item={
                'Id': 'spot_instance_warning',
                'LastWarningReceived': timestamp,
                'InstanceId': instance_id
            }
        )
        logger.info(f"Evento registrado en DynamoDB: {timestamp}")

        # Paso 2: Modificar el ASG para lanzar instancia On-Demand de reemplazo
        logger.info("Modificando ASG a 100% On-Demand...")
        client_ASG.update_auto_scaling_group(
            AutoScalingGroupName=asg_name,
            MixedInstancesPolicy={
                'InstancesDistribution': {
                    'OnDemandPercentageAboveBaseCapacity': 100
                }
            }
        )

        # Paso 3: Drenar la instancia Spot ANTES de que AWS la termine
        # ECS migra las tasks al resto del cluster ordenadamente
        logger.info(f"Iniciando drain de instancia Spot {instance_id}...")
        drained = drain_spot_instance(instance_id)

        # Paso 4: Esperar que el reemplazo On-Demand este listo en el cluster
        new_instance_ready = wait_for_new_ondemand_instance()

        if new_instance_ready:
            logger.info("Reemplazo On-Demand listo. Migracion sin downtime completada.")
        else:
            logger.warning("El reemplazo tardo mas de lo esperado. Revisar CloudWatch.")

        return {
            'statusCode': 200,
            'body': json.dumps({
                'message': f'Warning procesado para instancia {instance_id}',
                'asg_name': asg_name,
                'drained': drained,
                'replacement_ready': new_instance_ready
            })
        }

    except Exception as e:
        logger.error(f"Error: {str(e)}", exc_info=True)
        return {
            'statusCode': 500,
            'body': str(e)
        }
