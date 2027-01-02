curl -i -H "Accept: application/json" -H "Accept-Encoding: gzip" --compressed http://127.0.0.1:8080/orders
curl -i -H "Accept: application/json; q=0, */*; q=0.8" http://127.0.0.1:8080/orders
curl -i -H "Accept: application/json; q=0, text/csv; q=0, */*; q=0.8" http://127.0.0.1:8080/orders
curl -i -H "Accept: application/json" -H "Accept-Encoding: gzip; q=0, *" http://127.0.0.1:8080/orders
