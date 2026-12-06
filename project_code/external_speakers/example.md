curl -X POST http://localhost:8031/clear/

curl -X POST http://localhost:8031/text_to_user/ \
  -H "Content-Type: application/json" \
  -d '{"text": "Startup finished"}'