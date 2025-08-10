import requests

r = requests.get('https://szgmu.ru/priem2025/spec/stage1/html/stom_dog_agr.php')
print(r.text)