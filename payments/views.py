import json
import logging

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .models import MpesaTransaction

logger = logging.getLogger(__name__)


@csrf_exempt
def mpesa_callback(request):
    """Receives the Safaricom Daraja STK push callback."""
    if request.method != "POST":
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Method not allowed"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8"))
    except Exception:
        logger.warning("Invalid M-Pesa callback payload")
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Invalid payload"}, status=400)

    try:
        stk = body["Body"]["stkCallback"]
        checkout_id = stk.get("CheckoutRequestID")
        result_code = str(stk.get("ResultCode"))
        result_desc = stk.get("ResultDesc", "")
        metadata = stk.get("CallbackMetadata", {}).get("Item", [])
    except Exception:
        return JsonResponse({"ResultCode": 1, "ResultDesc": "Malformed callback"}, status=400)

    tx = MpesaTransaction.objects.filter(checkout_request_id=checkout_id).first()
    if not tx:
        return JsonResponse({"ResultCode": 0, "ResultDesc": "Unknown transaction"})

    tx.result_code = result_code
    tx.result_desc = result_desc

    if result_code == "0":
        receipt = ""
        for item in metadata:
            if item.get("Name") == "MpesaReceiptNumber":
                receipt = item.get("Value", "")
                break
        tx.mpesa_receipt_number = receipt
        tx.status = MpesaTransaction.Status.COMPLETED
    else:
        tx.status = MpesaTransaction.Status.FAILED

    tx.save()

    # The post_save signal on MpesaTransaction will create the UserSubscription
    # when status is COMPLETED and payment_type is SUBSCRIPTION.
    return JsonResponse({"ResultCode": 0, "ResultDesc": "Callback processed"})