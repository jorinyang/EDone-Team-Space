// Match the server's integer ledger. One yuan = 100 fen = 10^9 nanoyuan.
export const PER_FEN=10000000
export function yuan(nano, places=4){
  if(nano==null||!Number.isFinite(nano))return '待核对'
  const digits=Math.max(2,Math.min(9,places))
  if(nano>0&&nano<10**(9-digits))return '<¥'+(10**(-digits)).toFixed(digits)
  const amount=(nano/1e9).toFixed(digits)
  return '¥'+amount.replace(/(\.\d{2}[0-9]*?)0+$/,'$1')
}

export function parseFen(raw){
  const str=String(raw).trim()
  if(!/^(?:\d{1,7}(?:\.\d{0,2})?|\.\d{1,2})$/.test(str))return null
  const [unit,part='']=str.split('.')
  const fen=Number(unit)*100+Number(part.padEnd(2,'0'))
  return fen<=100000000?fen:null
}

// For the interactive reference calculator only. Actual settlement is server-side.
export function estimate(rate,counts){
  const {input,read,output,write,long_write}=counts
  const fresh=input-read-write-long_write
  if(![fresh,input,read,output,write,long_write].every(x=>Number.isSafeInteger(x)&&x>=0&&x<=10000000))return null
  let total=0n
  for(const [k,count] of Object.entries({input:fresh,read,output,write,long_write})){
    const [whole,part='']=rate[k].split('.')
    const price=BigInt(whole)*1000000n+BigInt(part.padEnd(6,'0'))
    total+=BigInt(count)*price
  }
  return Number((total+999n)/1000n)
}
