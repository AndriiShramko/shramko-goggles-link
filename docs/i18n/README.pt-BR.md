Traduzido do README em inglês no commit `818a319`; em caso de divergência, o README em inglês é o correto. [README em inglês](../../README.md).

# Shramko Goggles Link

> Shramko Goggles Link é um projeto independente, não oficial e de código aberto. Não é criado, endossado, patrocinado nem suportado pela DJI (SZ DJI Technology Co., Ltd.) ou por suas afiliadas. DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra e DJI Goggles N3 são marcas registradas de seu proprietário; são usados aqui apenas para indicar com quais óculos esta ferramenta funciona.

<img src="../../packaging/icon/shramko-goggles-link.png" alt="Ícone do Shramko Goggles Link: óculos com uma tela de PC no visor e um cabo USB" width="96" align="right">

**Espelhe a tela do seu PC nos DJI Goggles 3 ou DJI Goggles Integra pelo cabo USB — voe qualquer simulador de FPV nos seus óculos, com rastreamento de cabeça nos Goggles 3. Gratuito e de código aberto.** Sem entrada HDMI, sem placa de captura: um launcher transforma seu monitor em uma tela USB para os óculos e transmite em 1080p, até 100 fps.

Traduções da parte do usuário: [Français](README.fr.md) · [Nederlands](README.nl.md) · [Türkçe](README.tr.md) · [Italiano](README.it.md) · [Español](README.es.md) · [简体中文](README.zh-Hans.md) · [Magyar](README.hu.md) · [Polski](README.pl.md).

**Fale conosco no [Discord](https://discord.gg/rRDyyAXRv5):** faça perguntas, mostre seus voos, conheça os outros pilotos.

**Funciona nos DJI Goggles 3 e DJI Goggles Integra.** Muitos pilotos o usam nos Goggles 3 (firmware 01.00.1300, 1400 e 1600); no Integra foi usado por nós e por Canaill51 (firmware 01.09.00.00). Gratuito e de código aberto.

Nos Goggles 3, o programa usa o modo de serviço próprio dos óculos e coloca um pequeno receptor neles; quando você o fecha, os óculos voltam sozinhos para a tela da DJI. No Integra, ele usa a tela DJI Virtual Flight própria dos óculos e não instala nada neles. [Como funciona e o que saber →](../warnings.md)

<sub>Usar significa aceitar os termos de uso: software livre de código aberto (AGPL-3.0), fornecido como está, usado por sua conta e risco. [Termos →](../warnings.md#terms-of-use)</sub>

**▶ Baixe o instalador pronto e veja tudo o que ele faz → https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/**

**▶ Veja funcionando — demo de 35 s, DJI Goggles 3 conectado a um PC: https://youtu.be/kaMC9F0RkKg**

[![Demo do Shramko Goggles Link: a área de trabalho do Windows dentro dos DJI Goggles 3 via USB](https://img.youtube.com/vi/kaMC9F0RkKg/maxresdefault.jpg)](https://youtu.be/kaMC9F0RkKg)

> **Status (v1.7.0; as notas estão em [docs/releases/1.7.0.md](../releases/1.7.0.md); 1.6.9: [docs/releases/1.6.9.md](../releases/1.6.9.md); 1.6.8: [docs/releases/1.6.8.md](../releases/1.6.8.md); 1.6.7: [docs/releases/1.6.7.md](../releases/1.6.7.md); 1.6.6: [docs/releases/1.6.6.md](../releases/1.6.6.md); 1.6.5: [docs/releases/1.6.5.md](../releases/1.6.5.md); 1.6.4: [docs/releases/1.6.4.md](../releases/1.6.4.md); 1.6.3: [docs/releases/1.6.3.md](../releases/1.6.3.md); 1.6.2: [docs/releases/1.6.2.md](../releases/1.6.2.md)):** funciona ao vivo nos **DJI Goggles 3** e nos **DJI Goggles Integra**. A última verificação completa ao vivo de um instalador construído nos Goggles 3 é a de 1.6.0 (uma unidade, firmware 01.00.1400, 2026-12-05: do zero após um ciclo de energia a janela ficou pronta em 3,8 s, do Start até a imagem levou 29 s, Stop 4,3 s; uma série em um ciclo de energia e duas sessões de 5 minutos terminaram com os óculos de volta ao seu próprio estado; detalhes em [docs/releases/1.6.0.md](../releases/1.6.0.md) e [docs/STATUS.md](../STATUS.md)); um candidato a 1.6.1 foi executado nos mesmos Goggles 3 e passou nas verificações da janela do programa. Integra: o instalador construído mostrou uma imagem a 54-77 fps no nosso próprio Integra, e Canaill51 executou o 1.6.5 lançado no dele (firmware 01.09.00.00), por isso ele é suportado e não é mais chamado de experimental. **Goggles 2** seguem **experimental**: a janela os inicia apenas pela tela dos Goggles depois que uma caixa de risco é marcada, e não os verificamos nós mesmos (veja [abaixo](../../README.md#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)). O monitor do PC aparece dentro dos óculos via USB, 1080p, 50 ou 100 fps (99 enviados por segundo em um teste de 60 s com 1.4.0; 40-50 recebidos com um simulador na frente); nos Goggles 3 com rastreamento de cabeça, no Integra sem. Requer **Windows 10/11 64-bit**. Os Goggles 3 não precisam de **software da DJI**; Integra e Goggles 2 precisam do driver USB da DJI, que vem com o DJI Assistant 2. Gráficos AMD e Intel não foram verificados por nós. O download é um arquivo com sua versão no nome, `ShramkoGogglesLink-Setup-<version>.exe`.

> **🍎 macOS (porta não oficial):** espelhe a tela do seu Mac nos DJI Goggles 3 usando o codificador de hardware da Apple, a ~100 fps / 1080p com rastreamento de cabeça. Um pacote beta, 1.6.5, está na [página de download](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/): verificado nos óculos de jonkers71 em um Mac com chip Apple, não verificado em um Mac Intel. A configuração e o uso estão em **[mac/README.md](../../mac/README.md)**. Tem um Mac e quer ajudar? [#263](https://github.com/AndriiShramko/shramko-goggles-link/issues/263) leva dez minutos e não exige código; mais tarefas estão em [CONTRIBUTING](../../CONTRIBUTING.md). A porta em si foi testada em Apple Silicon (M1 Pro), macOS 15+, Goggles 3 firmware 01.00.1600.

> **🐧 Linux (experimental):** um launcher que você executa a partir do código-fonte, apenas para DJI Goggles 3: X11, e Wayland com `--capture pipewire`. Não o executamos nós mesmos nos óculos. Comece aqui: **[linux/README.md](../../linux/README.md)**.

---

## Perguntas que isso responde

- **Como uso meus DJI Goggles 3 como monitor de PC?** Conecte os óculos ao seu PC com o cabo USB e execute o Shramko Goggles Link. Ele transforma os óculos em uma tela USB e transmite sua tela do Windows para eles — sem HDMI, sem placa de captura.
- **Posso voar um simulador de FPV nos DJI Goggles 3?** Sim. Execute seu simulador (Liftoff, VelociDrone, nosso gratuito [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV), ou qualquer coisa na tela) e ele aparece nos óculos, com o rastreamento de cabeça dos óculos alimentando o simulador.
- **Tela de PC nos DJI Goggles 3 via USB com rastreamento de cabeça — isso é possível?** Sim, é exatamente o que esta ferramenta faz hoje: 1080p, ~100 fps, rastreamento de cabeça de 100 Hz encaminhado ao opentrack.
- **Preciso de uma placa de captura ou de uma porta HDMI nos óculos?** Não. Os DJI Goggles 3 não têm entrada HDMI; isto transmite H.264 codificado por hardware diretamente pelo cabo USB.
- **Posso tirar o rastreamento de cabeça dos DJI Goggles 3 para um jogo ou simulador de PC?** Sim — a posição dos óculos (yaw/pitch/roll, 100 Hz) é enviada ao opentrack (UDP 4242), para que você possa olhar ao redor.
- **Do que preciso para executá-lo?** Windows 10/11 64-bit e DJI Goggles 3 em um cabo USB-C (para um Integra veja [abaixo](../../README.md#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)). Nada mais: sem DJI Assistant 2, sem placa de vídeo específica. O programa configura o driver USB do Windows sozinho na primeira execução (uma confirmação do Windows).
- **Funciona com DJI Goggles Integra ou Goggles 2?** Integra: sim, desde 1.6.1 ele é suportado; o executamos no nosso próprio Integra (abra *More > DJI Virtual Flight* nos óculos primeiro; não há rastreamento de cabeça no Integra). Se o primeiro Start não mostrar nada, pressione Stop e Start novamente; 1.6.1 deve tornar isso mais raro, mas isso ainda não é comprovado. Goggles 2: apenas como experimento (a janela os inicia pela tela dos Goggles depois de uma caixa de risco), não os verificamos nós mesmos; veja [abaixo](../../README.md#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161). O N3 não é suportado. Os proprietários podem ajudar a pesquisa com as ferramentas experimentais (desligadas por padrão).
- **Funciona em um Mac ou no Linux?** Apenas com DJI Goggles 3. Mac: um pacote beta, [mac/README.md](../../mac/README.md). Linux: um launcher experimental a partir do código-fonte, [linux/README.md](../../linux/README.md).
- **Por que meu PC não vê os DJI Goggles 3 no USB de jeito nenhum?** Normalmente os óculos estão dormindo, desligados, ou foram ligados antes de o cabo ser conectado — veja [A janela diz "Waiting for the goggles"](../../README.md#the-window-says-waiting-for-the-goggles) abaixo.

## O que ele faz

Os óculos DJI não têm entrada HDMI, então normalmente não é possível mostrar um monitor de computador neles. O Shramko Goggles Link transforma os óculos em uma **tela USB para o seu PC**: ele captura a tela, a codifica em H.264 na sua GPU NVIDIA (NVENC), a envia pelo cabo USB para os óculos, onde um decodificador de hardware a coloca nas lentes. O resultado é bom o suficiente para voar um simulador: 1080p a 50 ou 100 quadros por segundo, com o rastreamento de cabeça dos óculos enviado de volta ao PC. O atraso que medimos, e o que cada número significa, está em [docs/STATUS.md](../STATUS.md).

- **Um launcher, sem passos manuais.** Ele detecta o modelo dos óculos via USB e executa o caminho certo para você.
- **DJI Goggles 3 (verificado ao vivo):** um receptor roda nos óculos via USB-debug (ADB) root; um transmissor Windows (`eyepiece-pc`) transmite NVENC H.264 e o protocolo Eyepiece. O root e o processo injetado duram até os óculos serem desligados; o SELinux é definido de volta para enforcing quando o programa para (ou ele imprime os passos de recuperação); os arquivos em `/vendor/natartos/` e `/data/local/tmp/` ficam até `--uninstall`. Ele nunca escreve em `/system`.
- **DJI Goggles Integra (suportado desde 1.6.1) e Goggles 2 (experimental):** pela tela *DJI Virtual Flight* embutida nos óculos; sem rastreamento de cabeça. O Integra foi executado em óculos reais com o instalador construído; os Goggles 2 apenas por um colaborador em código anterior.
- **Rastreamento de cabeça:** a orientação dos óculos (100 Hz) é encaminhada ao opentrack (UDP 4242) para que você possa olhar ao redor em um simulador.
- **Acompanhante do nosso simulador de FPV** — voe o [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) nos seus óculos.

## Requisitos

| Requisito | Necessário | Notas |
|---|---|---|
| Windows 10/11, 64-bit | Sim | para o instalador. Mac: pacote beta, veja [mac/README.md](../../mac/README.md). Linux: experimental, a partir do código-fonte, veja [linux/README.md](../../linux/README.md). Ambos apenas para Goggles 3 |
| Placa de vídeo | Qualquer | testada em ordem: NVIDIA (`h264_nvenc`), AMD (`h264_amf`), Intel (`h264_qsv`), depois o processador (`libx264`, 60 fps). Testado ao vivo: NVIDIA e apenas processador; AMD e Intel ainda não testados em hardware real. Integra e Goggles 2 funcionam apenas com NVIDIA ou AMD |
| DJI Assistant 2 | Não | apenas para Goggles 3 (Integra e Goggles 2 precisam do driver USB que vem com ele): funciona com o driver antigo dele (`libusb0_dji`), o novo (`libusb0_device`, Assistant de ago/2023 em diante) e sem ele: então o próprio driver WinUSB do Windows é vinculado aos óculos na primeira execução. Um DJI Assistant 2 aberto é fechado automaticamente, porque ele mantém os óculos só para si |
| **DJI Goggles 3** | **Verificado** | imagem, rastreamento de cabeça, vídeo 360 |
| DJI Goggles Integra | **Suportado** (1.6.1) | executado no nosso próprio Integra com o instalador construído; sem rastreamento de cabeça; abra *More > DJI Virtual Flight* nos óculos primeiro |
| DJI Goggles 2 | Experimental | inicia apenas pela tela dos Goggles depois de uma caixa de risco (ou `--experimental-bridge`); não verificado por nós no código lançado; o firmware 01.13.00.00 foi visto, sem alegação para outros |
| DJI Goggles N3 | Não suportado | apenas pesquisa |
| Android NDK r26+ | Apenas para compilar | apenas se você compilar o receptor para os óculos a partir do código-fonte (veja Quick start) |

## A janela diz "Waiting for the goggles"

Então o Windows não vê os óculos no USB de jeito nenhum, e nenhum programa pode mudar isso pelo lado do PC. Após 12 segundos a janela diz o que ela vê (um dispositivo DJI que não é óculos, um dispositivo que o Windows não conseguiu identificar, se estes óculos funcionaram neste PC antes) e o que fazer. As causas que encontramos em DJI Goggles 3 reais, da mais frequente para a menos:

| O que aconteceu | O que o PC vê | O que fazer |
|---|---|---|
| Os óculos estão dormindo ou desligados. Sozinhos eles adormecem, e após 10 minutos dormindo desligam | nada | coloque-os; se a tela permanecer escura, ligue-os: pressione o botão de energia uma vez, depois pressione novamente e segure por 2 segundos |
| Os óculos foram ligados **antes** de o cabo ser conectado. A porta USB-C deles fica então no modo destinado a um telefone | nada, embora os óculos estejam ligados e o cabo esteja bom | desligue e ligue os óculos novamente com o cabo conectado |
| Os óculos estão desligados, mas carregando pelo PC | os óculos são listados, mas não respondem nada | ligue-os; a janela continua sozinha |
| Um cabo apenas de carga, um hub, um plugue solto | nada, ou "Unknown USB Device" | o cabo USB-C da caixa dos óculos, uma porta no próprio PC |

Você não precisa iniciar as coisas em nenhuma ordem específica: a janela espera e continua sozinha quando os óculos aparecem. Ela também traz a imagem de volta sozinha depois que o cabo foi puxado ou os óculos foram reiniciados. Você pode ler essas mensagens sem nenhum hardware: `python scripts/simulate_waiting.py`.