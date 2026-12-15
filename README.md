# UNBØ

O ficheiro `order.json` lista os identificadores públicos de @unbo.studio pela ordem da grelha, da esquerda para a direita e de cima para baixo. O repositório não recebe imagens, vídeos nem legendas do Instagram.

O GitHub Actions agenda uma verificação de dez em dez minutos. A execução pode atrasar-se. A acção **Instagram grid** também permite iniciar uma verificação manual. O programa compara duas leituras da grelha com as publicações do perfil. Quando não consegue confirmar a ordem, mantém a última sequência válida. O contador do Instagram pode omitir uma publicação fixada.

O novo tema do Blogger lê o [feed público](https://unbo-studio-feed.afonsoquinta.chatgpt.site/feed.json). O serviço cruza os identificadores com os conteúdos públicos disponíveis no Instagram e conserva os resultados em memória por um minuto. Os ficheiros multimédia são transmitidos a pedido. O tema consulta o feed a cada dois minutos enquanto a página está visível e ao regressar ao separador.

Uma publicação precisa de uma hashtag para aparecer. O texto anterior à primeira hashtag dá o título e o texto seguinte dá a descrição. A etiqueta `#featured` oculta o texto e as etiquetas dessa publicação. Nos carrosséis é mostrado o primeiro elemento. A leitura depende da disponibilidade do perfil público do Instagram.
