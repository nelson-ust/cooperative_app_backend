#utils/s3_util.py
import os
from urllib.parse import urlparse
import boto3
from botocore.exceptions import ClientError
import logging
import mimetypes

def upload_file_to_s3(file_obj, bucket_name: str, object_name: str) -> str:
    """
    Uploads a file-like object to the specified S3 bucket and returns the public URL.

    Args:
        file_obj: A file-like object to upload.
        bucket_name (str): The S3 bucket name.
        object_name (str): The key under which the file will be stored in S3.

    Returns:
        str: The URL of the uploaded file.
    """
    s3_client = boto3.client(
        's3',
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        region_name=os.getenv("AWS_REGION")
    )
    try:
        s3_client.upload_fileobj(file_obj, bucket_name, object_name)
        region = os.getenv("AWS_REGION")
        url = f"https://{bucket_name}.s3.{region}.amazonaws.com/{object_name}"
        return url
    except ClientError as e:
        logging.error(e)
        raise e

def generate_presigned_url_pdf(object_name: str, expiration: int = 3600) -> str:
    """
    Generates a presigned URL for a PDF file stored in S3. The URL is set with a 
    'ResponseContentDisposition' of 'attachment', ensuring the PDF is downloaded.

    Args:
        object_name (str): The S3 object key.
        expiration (int): Time (in seconds) for the URL to remain valid.

    Returns:
        str: A presigned URL for the PDF.
    """
    s3_client = boto3.client(
        's3',
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        region_name=os.getenv("AWS_REGION")
    )
    bucket_name = os.getenv("S3_BUCKET_NAME")
    try:
        url = s3_client.generate_presigned_url(
            ClientMethod='get_object',
            Params={
                'Bucket': bucket_name,
                'Key': object_name,
                'ResponseContentDisposition': 'attachment',  # Forces download
                'ResponseContentType': 'application/pdf'
            },
            ExpiresIn=expiration
        )
        return url
    except ClientError as e:
        logging.error(e)
        raise e

def generate_presigned_url_image(object_name: str, expiration: int = 86400) -> str:
    """
    Generates a presigned URL for an image file stored in S3. The URL is set with a 
    'ResponseContentDisposition' of 'inline' so that the image renders directly in the browser.
    The function determines the content type from the file extension.

    Args:
        object_name (str): The S3 object key.
        expiration (int): Time (in seconds) for the URL to remain valid.

    Returns:
        str: A presigned URL for the image file that renders inline.
    """
    s3_client = boto3.client(
        's3',
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        region_name=os.getenv("AWS_REGION")
    )
    bucket_name = os.getenv("S3_BUCKET_NAME")
    # Determine the appropriate MIME type for the image.
    content_type, _ = mimetypes.guess_type(object_name)
    if content_type is None:
        content_type = "application/octet-stream"
    try:
        url = s3_client.generate_presigned_url(
            ClientMethod='get_object',
            Params={
                'Bucket': bucket_name,
                'Key': object_name,
                'ResponseContentDisposition': 'inline',  # Renders image in browser
                'ResponseContentType': content_type
            },
            ExpiresIn=expiration
        )
        return url
    except ClientError as e:
        logging.error(e)
        raise e




def extract_s3_key(s3_url: str) -> str:
    """
    Extracts the S3 object key from a full S3 URL.

    Args:
        s3_url (str): The full S3 URL (e.g., https://bucket-name.s3.region.amazonaws.com/object_key).

    Returns:
        str: The extracted object key.
    """
    parsed = urlparse(s3_url)
    # Remove the leading '/' if present.
    return parsed.path.lstrip("/")



def download_file_from_s3(object_name: str, local_path: str) -> None:
    """
    Download an S3 object to a local file.

    Args:
        object_name (str): The S3 key (object name).
        local_path (str): The path on disk where the file should be saved.

    Raises:
        ClientError: If the download fails.
    """
    bucket = os.getenv("S3_BUCKET_NAME")
    s3 = boto3.client(
        "s3",
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
        region_name=os.getenv("AWS_REGION"),
    )
    try:
        # This will stream the object from S3 into local_path
        s3.download_file(Bucket=bucket, Key=object_name, Filename=local_path)
    except ClientError as e:
        logging.error(f"Failed to download {object_name} from S3: {e}")
        raise



