export const PER_FEN:number
export function yuan(nano:number|null,places?:number):string
export function parseFen(raw:FormDataEntryValue|null):number|null
export type RateKey='input'|'read'|'output'|'write'|'long_write'
export type RateValues=Record<RateKey,string>
export type Rate=RateValues & {label:string,upto:number|null}
export type Book={source:string|null,as_of:string|null,usd:string|null,clock:boolean,note:string,rates:Rate[]}
export function estimate(rate:Rate,counts:Record<RateKey,number>):number|null
