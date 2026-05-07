# 1. Crear el Bucket S3
resource "aws_s3_bucket" "website_bucket" {
  bucket = "${var.project_name}-hola-mundo-choto" # Debe ser un nombre único global
}

# 2. Configurar el hosting estático
resource "aws_s3_bucket_website_configuration" "website_config" {
  bucket = aws_s3_bucket.website_bucket.id

  index_document {
    suffix = "index.html"
  }
}

# 3. Quitar el bloqueo de acceso público (Sino S3 no te deja mostrar nada)
resource "aws_s3_bucket_public_access_block" "public_block" {
  bucket = aws_s3_bucket.website_bucket.id

  block_public_acls       = false
  block_public_policy     = false
  ignore_public_acls      = false
  restrict_public_buckets = false
}

# 4. Política para que cualquiera pueda leer el "Hola Mundo"
resource "aws_s3_bucket_policy" "allow_public_access" {
  bucket = aws_s3_bucket.website_bucket.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid       = "PublicReadGetObject"
        Effect    = "Allow"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.website_bucket.arn}/*"
      }
    ]
  })
  depends_on = [aws_s3_bucket_public_access_block.public_block]
}

# 5. El archivo index.html "choto"
resource "aws_s3_object" "index" {
  bucket       = aws_s3_bucket.website_bucket.id
  key          = "index.html"
  content      = "<h1>Hola Mundo!</h1><p>Este es mi sitio medio choto desde S3.</p>"
  content_type = "text/html"
}

# Output para saber a qué URL entrar
output "website_url" {
  value = aws_s3_bucket_website_configuration.website_config.website_endpoint
}