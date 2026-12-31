# csv-cleaner

Limpa o CSV bagunçado que você recebe de outro sistema — em Python, só com a
biblioteca padrão — e mostra **exatamente o que mexeu**, para você auditar
antes de confiar no arquivo de saída.

## O problema

CSV de verdade quase nunca vem limpo: sai de sistema antigo em Latin-1, com
ponto e vírgula porque a vírgula é o decimal, cabeçalho `Nome Completo` com
acento e espaço, linha duplicada, linha vazia no meio, registro com coluna
faltando. Você abre na planilha, arruma na mão, e na semana seguinte o arquivo
vem igual e você arruma de novo. Limpeza de CSV é trabalho de script — desde
que o script não destrua dado em silêncio.

## Uso

```bash
# só analisa e mostra o relatório, sem escrever nada
python csv_cleaner.py clientes.csv --check

# limpa e grava em outro arquivo (o original fica intacto)
python csv_cleaner.py clientes.csv clientes-limpo.csv

# suas escolhas, quando o padrão não serve
python csv_cleaner.py clientes.csv limpo.csv --drop-empty-columns
python csv_cleaner.py clientes.csv limpo.csv --keep-duplicates --keep-headers
python csv_cleaner.py clientes.csv --check --json   # para outro script ler
```

Saída real de um arquivo Latin-1 com `;`, duplicada, linha vazia e coluna
faltando/sobrando:

```
codificação: latin-1 · delimitador: ';'
linhas: 5 -> 3
  vazias removidas: 1
  duplicadas removidas: 1
  com coluna faltando/sobrando, consertadas: 2
  células com espaço aparado: 1
cabeçalho: ['Nome Completo', 'E-mail', 'Cidade', 'Obs'] -> ['nome_completo', 'e_mail', 'cidade', 'obs']
```

## Decisões técnicas

- **Relatório antes da confiança.** Toda alteração é contada: linhas vazias,
  duplicadas, linhas com coluna faltando ou sobrando, células aparadas,
  colunas descartadas e o cabeçalho antes/depois. Com `--check` você vê o
  relatório sem escrever arquivo nenhum; com `--json`, outro script decide.
- **Codificação detectada, não chutada.** Tenta UTF-8 com e sem BOM e só cai
  para Latin-1 quando o UTF-8 falha — Latin-1 nunca falha, porque todo byte
  é um caractere válido, então ele é o fallback seguro para exportação de
  sistema antigo. A saída é sempre UTF-8, e o relatório diz o que foi lido.
- **Delimitador pela consistência, não pela contagem total.** O `csv.Sniffer`
  tenta primeiro; se ele não decidir, ganha o delimitador que aparece o mesmo
  número de vezes em quase todas as primeiras linhas. Contar no arquivo
  inteiro erra quando um campo de texto livre está cheio de vírgulas. E campo
  entre aspas com delimitador ou quebra de linha dentro é respeitado, porque
  quem lê é o módulo `csv`, não um `split`.
- **Duplicada só depois de aparar.** ` Ana Silva ` e `Ana Silva` são a mesma
  linha — a comparação acontece depois do trim, senão o espaço escondido
  mantém a duplicata viva. Cabeçalho repetido ganha sufixo (`nome`, `nome_2`)
  e cabeçalho vazio vira `coluna_N`, em vez de quebrar quem lê por nome.
- **Original intocável e escrita atômica.** Saída igual à entrada é recusada,
  sobrescrever exige `--force`, e a gravação vai para um temporário no mesmo
  diretório seguida de rename: se o processo morrer no meio, o destino
  continua sendo o arquivo antigo inteiro, nunca um CSV pela metade.
- **Código de saída para automação.** `0` quando limpa (ou só analisa), `2`
  para erro de uso — arquivo ausente, saída não informada, recusa de
  sobrescrita. Dá para colocar na frente de um pipeline de importação.

## Trade-offs

- Linha com coluna sobrando é truncada e com coluna faltando é completada com
  vazio. É o conserto que mantém o arquivo legível, mas o relatório conta
  quantas foram consertadas justamente para você investigar a origem se o
  número for alto — dado cortado pode ser sintoma, não sujeira.
- A detecção de delimitador é heurística: num arquivo de uma coluna só, ou
  com texto livre muito irregular, force com `--delimiter` em vez de brigar
  com o palpite.
- Normalizar o cabeçalho muda nome de coluna que outro sistema talvez espere
  (`Nome Completo` vira `nome_completo`). É o que você quer para consumir no
  seu código; se o destino espera o nome original, use `--keep-headers`.
- Não converte tipo: número continua texto, data continua texto. Limpar a
  estrutura e interpretar o conteúdo são responsabilidades diferentes — quem
  importa decide o tipo com o arquivo já consistente.

## Testes

```bash
python -m unittest test_csv_cleaner -v
```

8 testes cobrem o CSV brasileiro com `;` e bagunça completa, campo entre
aspas com delimitador e quebra de linha, manter duplicadas/cabeçalho,
descartar coluna vazia, cabeçalho vazio, BOM, fallback Latin-1 e detecção de
tab e pipe.
