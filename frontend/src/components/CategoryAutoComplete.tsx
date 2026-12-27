import {useState} from 'react';
import {AutoComplete} from 'antd';
import type {AutoCompleteProps} from 'antd';

type Props = Omit<AutoCompleteProps, 'options' | 'filterOption'> & {categories:string[]};

export default function CategoryAutoComplete({categories, onFocus, onSearch, ...props}:Props) {
  const [searching,setSearching]=useState(false);
  const [open,setOpen]=useState(false);
  return <AutoComplete
    {...props}
    allowClear
    open={open}
    popupMatchSelectWidth={false}
    styles={{popup:{root:{zIndex:1600}}}}
    options={[...new Set(categories.filter(Boolean))].map(value=>({value}))}
    filterOption={(input,option)=>!searching||String(option?.value||'').toLowerCase().includes(input.toLowerCase())}
    onFocus={event=>{setSearching(false);setOpen(true);onFocus?.(event)}}
    onOpenChange={setOpen}
    onSearch={value=>{setSearching(true);setOpen(true);onSearch?.(value)}}
  />;
}
