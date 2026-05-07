# --- ECS CLUSTER ---
resource "aws_ecs_cluster" "main" {
  name = "${var.project_name}-cluster"

  tags = {
    Name = "${var.project_name}-cluster"
  }
}

# --- LATEST ECS OPTIMIZED AMI ---
data "aws_ssm_parameter" "ecs_optimized_ami" {
  name = "/aws/service/ecs/optimized-ami/amazon-linux-2023/recommended/image_id"
}

# --- LAUNCH TEMPLATE ---
resource "aws_launch_template" "ecs_ec2" {
  name_prefix   = "${var.project_name}-lt-"
  image_id      = data.aws_ssm_parameter.ecs_optimized_ami.value
  instance_type = "t3.medium"

  iam_instance_profile {
    name = aws_iam_instance_profile.ecs_instance_profile.name
  }

  network_interfaces {
    associate_public_ip_address = false
    security_groups             = [aws_security_group.ecs_instances.id]
  }

  # Registra la instancia en el cluster ECS automaticamente
  user_data = base64encode(<<-EOF
    #!/bin/bash
    # Configuración de ECS
    echo ECS_CLUSTER=${aws_ecs_cluster.main.name} >> /etc/ecs/ecs.config
    echo ECS_ENABLE_SPOT_INSTANCE_DRAINING=true >> /etc/ecs/ecs.config
    
    # Instalación del sitio web choto
    yum install -y httpd
    systemctl start httpd
    systemctl enable httpd
    echo "<h1>SITIO SPOT UNICO</h1><p>Atendido por ECS Instance: $(curl -s http://169.254.169.254/latest/meta-data/instance-id)</p>" > /var/www/html/index.html
  EOF
  )

  tag_specifications {
    resource_type = "instance"
    tags = {
      Name = "${var.project_name}-ecs-instance"
    }
  }

  lifecycle {
    create_before_destroy = true
  }
}

# --- AUTO SCALING GROUP MIXED (80% Spot / 20% On-Demand) ---
resource "aws_autoscaling_group" "mixed" {
  name                = "${var.project_name}-asg-mixed"
  min_size            = 2
  max_size            = 4
  desired_capacity    = 2
  vpc_zone_identifier = aws_subnet.private[*].id

  health_check_grace_period = 0
  health_check_type         = "EC2"
  protect_from_scale_in     = false

  mixed_instances_policy {
    launch_template {
      launch_template_specification {
        launch_template_id = aws_launch_template.ecs_ec2.id
        version            = "$Latest"
      }

      # Multiples tipos de instancia para mayor disponibilidad Spot
      override {
        instance_type = "t3.micro"
      }
      override {
        instance_type = "t2.medium"
      }
    }

    instances_distribution {
      on_demand_percentage_above_base_capacity = var.on_demand_percentage  # 20%
      spot_allocation_strategy                 = "price-capacity-optimized"
    }
  }

  # Habilita Capacity Rebalancing - genera el evento de rebalance ANTES del warning
  capacity_rebalance = true

  tag {
    key                 = "Name"
    value               = "${var.project_name}-ecs-instance"
    propagate_at_launch = true
  }

  tag {
    key                 = "AmazonECSManaged"
    value               = "true"
    propagate_at_launch = true
  }
}

# --- ECS CAPACITY PROVIDER ---
resource "aws_ecs_capacity_provider" "mixed" {
  name = "${var.project_name}-cp-1"

  auto_scaling_group_provider {
    auto_scaling_group_arn         = aws_autoscaling_group.mixed.arn
    managed_termination_protection = "DISABLED"

    managed_scaling {
      maximum_scaling_step_size = 4
      minimum_scaling_step_size = 1
      status                    = "ENABLED"
      target_capacity           = 100
    }
  }
}

# --- ATTACH CAPACITY PROVIDER TO CLUSTER ---
resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name       = aws_ecs_cluster.main.name
  capacity_providers = [aws_ecs_capacity_provider.mixed.name]

  default_capacity_provider_strategy {
    capacity_provider = aws_ecs_capacity_provider.mixed.name
    weight            = 1
    base              = 0
  }
}
