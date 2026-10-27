# OpenRSI
```text
OpenRSI/                    
├── cli/                        
│   ├── main.py                 
│   └── interactive.py          
│
├── config/                     
│   ├── settings.py             
│   └── prompts.yaml            
│
├── agent/                      
│   ├── loop.py                 
│   ├── llm_client.py           
│   └── context.py              
│
├── robot/                      
│   ├── hardware.py             
│   ├── primitives.py           
│   └── policy.py               
│
├── runtime/                    
│   ├── state.py                
│   └── monitor.py              
│
├── memory/                     
│   ├── store.py                
│   └── compressor.py           
│
├── tools/                      
│   ├── primitive_tools.py      
│   ├── wam_tool.py             
│   ├── probe_tool.py           
│   └── api_tools.py            
│
├── benchmark/                  
│   ├── env_wrapper.py          
│   └── tasks.py                
│
├── third_party/                
│
└── utils/                      
    ├── logger.py               
    ├── types.py                
    └── helpers.py              
```